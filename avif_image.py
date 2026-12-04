# Copyright © 2026 Aha80
# SPDX-License-Identifier: Python-2.0.1
#
# This file is part of rpnimgstacker. See COPYING for the license terms.

"""Read and write native AVIF sample planes through libavif's Y4M tools."""

from array import array
from dataclasses import dataclass
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import BinaryIO

__version__ = ("0.1.0", "2026-12-04")


def run_codec(*args: str | Path) -> str:
    try:
        result = subprocess.run(
            args, check=True, capture_output=True, text=True)
    except FileNotFoundError as exc:
        raise ValueError(
            f"install libavif's {args[0]} command and add it to PATH") from exc
    except subprocess.CalledProcessError as exc:
        raise ValueError(exc.stderr.strip() or f"{args[0]} failed") from exc
    return result.stdout


def read_samples(data: bytes, depth: int) -> array:
    samples = array("B" if depth == 8 else "H")
    samples.frombytes(data)
    if depth > 8 and sys.byteorder == "big":
        samples.byteswap()
    return samples


def write_samples(stream: BinaryIO, samples: array, depth: int) -> None:
    if depth == 8 and samples.typecode == "B":
        stream.write(memoryview(samples))
        return

    import numpy as np

    values = np.asarray(samples)
    maximum = (1 << depth) - 1
    in_range = values.min(initial=0) >= 0 and values.max(initial=0) <= maximum
    if not in_range:
        values = np.clip(values, 0, maximum)
    if values.dtype.kind == "f":
        if not in_range:
            # Like the previous scalar clamp, map NaN to the lower bound.
            np.fmax(values, 0, out=values)
        values = np.rint(values, out=None if in_range else values)

    dtype = "u1" if depth == 8 else "<u2"
    stream.write(memoryview(values.astype(dtype, copy=False)))


def y4m_layout(header: bytes) -> tuple[int, dict[str, tuple[int, int]]]:
    fields = {field[:1]: field[1:] for field in header.split()[1:]}
    width, height = int(fields[b"W"]), int(fields[b"H"])
    color = fields[b"C"].decode("ascii")
    match = re.fullmatch(r"(444|422|420|mono)(?:p?(10|12)|jpeg|mpeg2)?", color)
    if not match:
        raise ValueError(f"unsupported Y4M pixel format: {color}")
    sampling, bits = match.groups()
    depth = int(bits or 8)
    dimensions = {"y": (width, height)}
    if sampling != "mono":
        chroma_width = width if sampling == "444" else (width + 1) // 2
        chroma_height = (height + 1) // 2 if sampling == "420" else height
        dimensions.update(u=(chroma_width, chroma_height),
                          v=(chroma_width, chroma_height))
    return depth, dimensions


@dataclass
class AvifImage:
    header: bytes
    depth: int
    planes: dict[str, array]
    cicp: str

    @property
    def maximum(self) -> int:
        return (1 << self.depth) - 1

    @property
    def plane_dimensions(self) -> dict[str, tuple[int, int]]:
        return y4m_layout(self.header)[1]

    @classmethod
    def read(cls, source: Path) -> "AvifImage":
        with TemporaryDirectory() as folder:
            y4m = Path(folder) / "image.y4m"
            info = run_codec("avifdec", "--info", source)
            if not re.search(r", 1 frame\s*$", info, re.MULTILINE):
                raise ValueError("only still AVIF images are supported")
            if not re.search(r"Alpha\s*:\s*Absent", info):
                raise ValueError("AVIF images with alpha are unsupported")
            if not re.search(r"Transformations:\s*None", info):
                raise ValueError(
                    "AVIF images with container transforms are unsupported")
            color_codes = []
            for label in (r"Color Primaries", r"Transfer Char\.",
                          r"Matrix Coeffs\."):
                match = re.search(rf"{label}\s*:\s*(\d+)", info)
                if match is None:
                    raise ValueError("could not read AVIF color metadata")
                color_codes.append(match[1])
            cicp = "/".join(color_codes)
            run_codec("avifdec", source, y4m)
            header, frame, payload = y4m.read_bytes().split(b"\n", 2)

        if frame != b"FRAME":
            raise ValueError("unexpected Y4M frame header")
        depth, dimensions = y4m_layout(header)

        planes = {}
        offset = 0
        for channel, (width, height) in dimensions.items():
            end = offset + width * height * (1 if depth == 8 else 2)
            planes[channel] = read_samples(payload[offset:end], depth)
            offset = end
        if len(payload) != offset:
            raise ValueError("unexpected Y4M frame length")
        return cls(header, depth, planes, cicp)

    @classmethod
    def read_jpeg(cls, source: Path) -> "AvifImage":
        return cls._read_raster(source, "JPEG")

    @classmethod
    def read_png(cls, source: Path) -> "AvifImage":
        return cls._read_raster(source, "PNG")

    @classmethod
    def _read_raster(cls, source: Path, file_type: str) -> "AvifImage":
        """Encode raster inputs as AVIF before reading their working planes."""
        from PIL import Image, ImageOps

        with TemporaryDirectory() as folder:
            normalized = source.absolute()
            avif = Path(folder) / "source.avif"
            with Image.open(source, formats=(file_type,)) as original:
                if getattr(original, "n_frames", 1) != 1:
                    raise ValueError("only still images are supported")
                has_alpha = (
                    "A" in original.getbands() or "transparency" in original.info
                )
                if file_type == "JPEG" or has_alpha or original.getexif().get(274, 1) != 1:
                    image = ImageOps.exif_transpose(original)
                    if has_alpha:
                        rgba = image.convert("RGBA")
                        image = Image.new("RGB", rgba.size)
                        image.paste(rgba, mask=rgba.getchannel("A"))
                    elif file_type == "JPEG" and image.mode not in {"L", "RGB"}:
                        image = image.convert("RGB")
                    normalized = Path(folder) / "source.png"
                    image.save(normalized, compress_level=0)
            run_codec("avifenc", "-q", "100", normalized, avif)
            return cls.read(avif)

    def write(self, destination: Path) -> None:
        with TemporaryDirectory(dir=destination.parent) as folder:
            y4m = Path(folder) / "image.y4m"
            encoded = Path(folder) / "image.avif"
            with y4m.open("wb") as stream:
                stream.write(self.header + b"\nFRAME\n")
                for samples in self.planes.values():
                    write_samples(stream, samples, self.depth)
            run_codec("avifenc", "-q", "100", "--cicp",
                      self.cicp, y4m, encoded)
            encoded.replace(destination)

    def write_png(self, destination: Path) -> None:
        """Render the processed AVIF planes to PNG and publish the result."""
        self._write_decoded(destination)

    def write_jpeg(self, destination: Path, quality: int) -> None:
        """Render the processed AVIF planes to JPEG at the requested quality."""
        self._write_decoded(destination, "--quality", str(quality))

    def _write_decoded(self, destination: Path, *options: str) -> None:
        with TemporaryDirectory(dir=destination.parent) as folder:
            avif = Path(folder) / "image.avif"
            decoded = Path(folder) / f"image{destination.suffix}"
            self.write(avif)
            run_codec("avifdec", *options, avif, decoded)
            decoded.replace(destination)
