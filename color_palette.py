# Copyright © 2026 Aha80
# SPDX-License-Identifier: Python-2.0.1
#
# This file is part of rpnimgstacker. See COPYING for the license terms.

"""Extract reusable color profiles and match image sample distributions."""

from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from avif_image import AvifImage, run_codec

__version__ = ("0.0.3", "2026-12-03")

MATRIX_WEIGHTS = {
    "1": (.2126, .0722),   # BT.709
    "4": (.30, .11),      # FCC
    "6": (.299, .114),    # BT.601
    "7": (.212, .087),    # SMPTE 240M
    "9": (.2627, .0593),  # BT.2020 non-constant luminance
}


def _read_rgb_pixels(source: Path):
    import numpy as np
    from PIL import Image, ImageCms, ImageOps

    with Image.open(source, formats=("PNG", "JPEG")) as original:
        image = ImageOps.exif_transpose(original)
        visible = None
        if "A" in image.getbands() or "transparency" in image.info:
            visible = np.asarray(image.convert("RGBA").getchannel("A")) > 0

        profile = image.info.get("icc_profile")
        if profile:
            if image.mode == "LA":
                image = image.getchannel("L")
            elif image.mode not in {"RGB", "L", "CMYK"}:
                image = image.convert("RGB")
            try:
                rgb = ImageCms.profileToProfile(
                    image, BytesIO(profile), ImageCms.createProfile("sRGB"),
                    outputMode="RGB",
                )
            except ImageCms.PyCMSError as exc:
                raise ValueError(f"could not convert the embedded color profile: {exc}") from exc
        else:
            rgb = image.convert("RGB")

        pixels = np.asarray(rgb)
        return pixels.reshape(-1, 3) if visible is None else pixels[visible]


def extract_profile(source: Path) -> dict:
    import numpy as np
    from PIL import Image

    if not source.is_file():
        raise ValueError(f"reference image does not exist or is not a file: {source}")
    if source.suffix.lower() == ".avif":
        with TemporaryDirectory() as folder:
            png = Path(folder) / "reference.png"
            run_codec("avifdec", "--depth", "8", source.absolute(), png)
            pixels = _read_rgb_pixels(png)
    else:
        pixels = _read_rgb_pixels(source)
    if not len(pixels):
        raise ValueError("the reference image has no visible pixels")

    quantized = Image.fromarray(pixels.reshape(1, -1, 3)).quantize(colors=64)
    palette = quantized.getpalette()
    counts = np.bincount(np.asarray(quantized).ravel(), minlength=64)
    swatches = [
        {"rgb": palette[index * 3:index * 3 + 3], "pixels": int(counts[index])}
        for index in sorted(np.flatnonzero(counts), key=lambda i: (-counts[i], i))
    ]

    def histogram(samples):
        bins = np.clip(np.rint(samples), 0, 255).astype(np.uint8)
        return np.bincount(bins, minlength=256).tolist()

    red, green, blue = pixels.T.astype(np.float64)
    histograms = {
        "0": {channel: histogram(samples) for channel, samples in (
            ("y", green), ("u", blue), ("v", red)
        )}
    }
    for matrix, (kr, kb) in MATRIX_WEIGHTS.items():
        y = green + kr * (red - green) + kb * (blue - green)
        histograms[matrix] = {
            "y": histogram(y),
            "u": histogram(128 + (blue - y) / (2 * (1 - kb))),
            "v": histogram(128 + (red - y) / (2 * (1 - kr))),
        }
    return {
        "format": "rpnimgstacker-color-palette",
        "version": 1,
        "source": source.name,
        "pixels": len(pixels),
        "colors": swatches,
        "histograms": histograms,
    }


def save_palette(source: Path, destination: Path) -> None:
    profile = extract_profile(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as folder:
        temporary = Path(folder) / "palette.json"
        temporary.write_text(json.dumps(profile, indent=2) + "\n", encoding="utf-8")
        temporary.replace(destination)


def read_palette(source: Path) -> dict:
    profile = json.loads(source.read_text(encoding="utf-8"))
    if (
        not isinstance(profile, dict)
        or profile.get("format") != "rpnimgstacker-color-palette"
        or profile.get("version") != 1
        or not isinstance(profile.get("histograms"), dict)
    ):
        raise ValueError(f"unsupported color palette: {source}")
    return profile


def image_profile(image: AvifImage) -> dict:
    with TemporaryDirectory() as folder:
        png = Path(folder) / "reference.png"
        image.write_png(png)
        return extract_profile(png)


def match_palette(image: AvifImage, profile: dict, channels: tuple[str, ...]) -> None:
    from array import array

    import numpy as np

    matrix = image.cicp.rsplit("/", 1)[-1]
    if matrix != "0" and matrix not in MATRIX_WEIGHTS:
        matrix = "6"
    histograms = profile["histograms"].get(matrix)
    if not isinstance(histograms, dict):
        raise ValueError(f"palette is missing histograms for color matrix {matrix}")

    scale = 1 << (image.depth - 8)
    limited = b"XCOLORRANGE=LIMITED" in image.header.split()
    planes = {}
    for channel in channels:
        counts = histograms.get(channel)
        if (
            not isinstance(counts, list) or len(counts) != 256
            or any(type(count) is not int or count < 0 for count in counts)
            or not any(counts)
        ):
            raise ValueError(f"palette contains an invalid {channel.upper()} histogram")

        if channel == "y" or matrix == "0":
            offset = 16 * scale if limited else 0
            span = 219 * scale if limited else image.maximum
            center = 0
        else:
            offset = 128 * scale
            span = 224 * scale if limited else image.maximum
            center = 128

        samples = np.asarray(image.planes[channel], dtype=np.float64)
        normalized = np.clip(center + (samples - offset) * 255 / span, 0, 255)
        bins = np.rint(normalized).astype(np.uint8)
        source = np.bincount(bins, minlength=256)
        reference = np.asarray(counts, dtype=np.float64)
        if np.array_equal(source / source.sum(), reference / reference.sum()):
            continue

        # Midpoint quantiles give constant inputs the reference median.
        used = np.flatnonzero(source)
        target = np.flatnonzero(reference)
        source_quantiles = (source.cumsum() - source / 2) / source.sum()
        target_quantiles = (reference.cumsum() - reference / 2) / reference.sum()
        mapped = np.interp(source_quantiles[used], target_quantiles[target], target)
        matched = np.interp(normalized, used, mapped)
        output = (matched - center) * span / 255 + offset
        planes[channel] = array("d", np.clip(output, 0, image.maximum))
    image.planes.update(planes)
