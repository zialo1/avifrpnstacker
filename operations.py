# Copyright © 2026 Aha80
# SPDX-License-Identifier: Python-2.0.1
#
# This file is part of rpnimgstacker. See COPYING for the license terms.

from array import array
import ast
from ast import Call, Expr, Name, literal_eval, parse
from collections.abc import Callable, Generator
from dataclasses import dataclass, field
from fractions import Fraction
from functools import cached_property
from math import cos, hypot, isfinite, radians, sin
import operator
from pathlib import Path
import random
from string import Formatter
from tempfile import TemporaryDirectory

from avif_image import AvifImage, y4m_layout
from color_palette import MATRIX_WEIGHTS, image_profile, match_palette, read_palette

__version__ = ("0.1.0", "2026-12-04")


class IMOP:
    pass


class iflip(IMOP):
    @staticmethod
    def apply(value: str, image: AvifImage | None, channels: tuple[str, ...]) -> None:
        direction = value.strip()
        if direction not in {"0", "1"}:
            raise ValueError("flip requires 0 (vertical) or 1 (horizontal)")
        if image is None:
            return

        dimensions = image.plane_dimensions
        for channel in channels:
            width, height = dimensions[channel]
            samples = image.planes[channel]
            flipped = array(samples.typecode)
            rows = reversed(
                range(height)) if direction == "0" else range(height)
            for row in rows:
                start = row * width
                line = samples[start:start + width]
                if direction == "1":
                    line.reverse()
                flipped.extend(line)
            image.planes[channel] = flipped


@dataclass(frozen=True)
class isetfontsize(IMOP):
    size: int

    def __post_init__(self) -> None:
        if self.size <= 0:
            raise ValueError("font size must be a positive integer")


class isetfocus(IMOP):
    @staticmethod
    def parse(argument: str) -> tuple[int, int]:
        try:
            x, y = map(int, argument.split(","))
        except ValueError as exc:
            raise ValueError("focus requires two integer coordinates") from exc
        return x, y


class inoise(IMOP):
    @staticmethod
    def apply(
        alpha: float, image: AvifImage | None, channels: tuple[str, ...]
    ) -> None:
        """Add zero-mean Gaussian noise to each selected sample."""
        if not isfinite(alpha) or alpha < 0:
            raise ValueError("alpha must be finite and nonnegative")
        if alpha == 0 or image is None:
            return

        for channel in channels:
            image.planes[channel] = array(
                "d",
                (finite(sample + random.gauss(0, alpha))
                 for sample in image.planes[channel]),
            )


class igrid(IMOP):
    @staticmethod
    def apply(argument: str, image: AvifImage | None, channels: tuple[str, ...],
              color: str | None = None) -> None:
        try:
            x, y = map(int, argument.split(","))
        except ValueError as exc:
            raise ValueError("grid requires two positive integer spacings") from exc
        if x <= 0 or y <= 0:
            raise ValueError("grid requires two positive integer spacings")

        rgb = ifontcolor.named(color) if color is not None else None
        if image is None:
            return

        from PIL import Image, ImageDraw

        if rgb is None:
            channels = ("y",) if "y" in channels else ()
            targets = {"y": 222 << (image.depth - 8)}
        else:
            targets = color_samples(image, rgb)

        width, height = image.plane_dimensions["y"]
        if not channels or (x >= width and y >= height):
            return

        mask = Image.new("L", (width, height))
        draw = ImageDraw.Draw(mask)
        for column in range(x, width, x):
            draw.line((column, 0, column, height - 1), fill=255)
        for row in range(y, height, y):
            draw.line((0, row, width - 1, row), fill=255)
        paint_samples(mask, (0, 0), image, channels, targets)


RGB = tuple[int, int, int]
WHITE: RGB = (255, 255, 255)


class ifontcolor(IMOP):
    miller_hues: dict[str, RGB] = {
        "red": (200, 50, 58),
        "red-orange": (231, 93, 50),
        "yellow-orange": (242, 165, 43),
        "yellow": (235, 203, 50),
        "yellow-green": (148, 184, 66),
        "green": (56, 136, 70),
        "blue-green": (0, 132, 116),
        "turquoise": (55, 189, 178),
        "blue": (52, 92, 178),
        "purple": (116, 70, 168),
        "red-purple": (173, 64, 124),
    }
    colors: dict[str, RGB] = {
        **miller_hues,
        "navy": (0, 0, 128),
        "silver": (192, 192, 192),
        "coal": (36, 33, 36),
        "white": WHITE,
        "brown": (165, 42, 42),
        "violet": (238, 130, 238),
        "black": (0, 0, 0),
        "cyan": (0, 255, 255),
        "magenta": (255, 0, 255),
        "olive": (128, 128, 0),
    }

    @classmethod
    def names(cls) -> list[str]:
        return sorted(cls.colors)

    @staticmethod
    def rgb(argument: str) -> RGB:
        try:
            red, green, blue = map(int, argument.split(","))
        except ValueError as exc:
            raise ValueError("fontcolorrgb requires three integers from 0 to 255") from exc
        if not all(0 <= value <= 255 for value in (red, green, blue)):
            raise ValueError("fontcolorrgb requires three integers from 0 to 255")
        return red, green, blue

    @classmethod
    def named(cls, argument: str) -> RGB:
        name = argument.strip()
        if name.startswith(('"', "'")):
            try:
                name = literal_eval(name)
            except (SyntaxError, ValueError) as exc:
                raise ValueError("fontcolor requires a color name") from exc
            if not isinstance(name, str):
                raise ValueError("fontcolor requires a color name")
        name = name.casefold()
        try:
            return cls.colors[name]
        except KeyError:
            raise ValueError(f"unknown font color: {name!r}") from None


class ilabel(IMOP):
    @staticmethod
    def apply(
        text: str,
        focus: tuple[int, int],
        size: int,
        image: AvifImage,
        channels: tuple[str, ...],
        color: RGB = WHITE,
    ) -> None:
        if not text:
            return

        from PIL import Image, ImageDraw, ImageFont

        dimensions = image.plane_dimensions
        width, height = dimensions["y"]
        x, y = focus
        baseline = y + size
        font = ImageFont.load_default(size=size)
        mask_draw = ImageDraw.Draw(Image.new("L", (1, 1)))
        left, top, right, bottom = mask_draw.textbbox(
            (x, baseline), text, font=font, anchor="ls"
        )
        if right > width:
            return

        left, top = max(0, left), max(0, top)
        bottom = min(height, bottom)
        if left >= right or top >= bottom:
            return

        mask = Image.new("L", (right - left, bottom - top))
        ImageDraw.Draw(mask).text(
            (x - left, baseline - top), text, fill=255, font=font, anchor="ls"
        )
        paint_color(mask, (left, top), image, channels, color)


def color_samples(image: AvifImage, color: RGB) -> dict[str, float]:
    red, green, blue = (value / 255 for value in color)
    matrix = image.cicp.rsplit("/", 1)[-1]
    scale = 1 << (image.depth - 8)
    limited = b"XCOLORRANGE=LIMITED" in image.header.split()
    black = 16 * scale if limited else 0
    span = 219 * scale if limited else image.maximum
    if matrix == "0":
        return {"y": black + green * span, "u": black + blue * span,
                "v": black + red * span}

    kr, kb = MATRIX_WEIGHTS.get(matrix, MATRIX_WEIGHTS["6"])

    y = green + kr * (red - green) + kb * (blue - green)
    center = 128 * scale
    chroma_span = 224 * scale if limited else image.maximum
    return {
        "y": black + y * span,
        "u": center + chroma_span * (blue - y) / (2 * (1 - kb)),
        "v": center + chroma_span * (red - y) / (2 * (1 - kr)),
    }


def paint_white(mask, origin, image: AvifImage, channels: tuple[str, ...]) -> None:
    paint_color(mask, origin, image, channels, WHITE)


def paint_color(mask, origin, image: AvifImage, channels: tuple[str, ...],
                color: RGB) -> None:
    paint_samples(mask, origin, image, channels, color_samples(image, color))


def paint_samples(mask, origin, image: AvifImage, channels: tuple[str, ...],
                  targets: dict[str, float]) -> None:
    left, top = origin
    right, bottom = left + mask.width, top + mask.height
    dimensions = image.plane_dimensions
    width, height = dimensions["y"]
    pixels = mask.load()

    for channel in channels:
        plane_width, plane_height = dimensions[channel]
        block_width = (width + plane_width - 1) // plane_width
        block_height = (height + plane_height - 1) // plane_height
        coverage: dict[int, int] = {}
        for row in range(top, bottom):
            row_start = row // block_height * plane_width
            for column in range(left, right):
                opacity = pixels[column - left, row - top]
                if opacity:
                    index = row_start + column // block_width
                    coverage[index] = coverage.get(index, 0) + opacity

        target = min(image.maximum, max(0, targets[channel]))
        if coverage:
            samples = array("d", image.planes[channel])
            for index, opacity in coverage.items():
                row, column = divmod(index, plane_width)
                cell_width = min(block_width, width - column * block_width)
                cell_height = min(
                    block_height, height - row * block_height)
                alpha = opacity / (255 * cell_width * cell_height)
                samples[index] += (target - samples[index]) * alpha
            image.planes[channel] = samples


class iturtle(IMOP):
    """Interpret drawing calls and rasterize their paths on an image mask."""

    aliases = {
        "fd": "forward", "bk": "backward", "back": "backward",
        "lt": "left", "rt": "right", "pu": "penup", "pd": "pendown",
        "setpos": "goto", "setposition": "goto", "seth": "setheading",
        "width": "pensize",
    }
    arity = {
        "forward": 1, "backward": 1, "left": 1, "right": 1, "goto": 2,
        "penup": 0, "pendown": 0, "setheading": 1, "pensize": 1,
        "circle": 1,
    }

    numeric_operators = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
    }

    @classmethod
    def number(cls, expression: ast.expr, variables: dict[str, int]) -> int | float:
        if isinstance(expression, Name) and expression.id in variables:
            value = variables[expression.id]
        elif isinstance(expression, ast.BinOp) and type(expression.op) in cls.numeric_operators:
            calculate = cls.numeric_operators[type(expression.op)]
            value = calculate(cls.number(expression.left, variables),
                              cls.number(expression.right, variables))
        elif isinstance(expression, ast.UnaryOp) and isinstance(expression.op, (ast.UAdd, ast.USub)):
            operand = cls.number(expression.operand, variables)
            value = -operand if isinstance(expression.op, ast.USub) else operand
        elif isinstance(expression, ast.Constant):
            value = expression.value
        else:
            raise ValueError("turtle expects a number or loop-variable expression")
        if type(value) not in (int, float) or not -1e6 <= value <= 1e6:
            raise ValueError("turtle values must be numbers within ±1000000")
        return value

    @classmethod
    def calls(cls, code: str):
        try:
            if code.startswith(('"', "'")):
                code = literal_eval(code)
                if not isinstance(code, str):
                    raise ValueError("turtle requires drawing code")
            statements = parse(code.strip()).body
        except SyntaxError as exc:
            raise ValueError("invalid turtle drawing code") from exc

        remaining = 100_000

        def run(block: list[ast.stmt], variables: dict[str, int]):
            nonlocal remaining
            for statement in block:
                remaining -= 1
                if remaining < 0:
                    raise ValueError("turtle exceeds 100000 drawing steps")

                if isinstance(statement, ast.For):
                    bounds = statement.iter
                    if (
                        not isinstance(statement.target, Name) or statement.orelse
                        or not isinstance(bounds, Call) or not isinstance(bounds.func, Name)
                        or bounds.func.id != "range" or bounds.keywords
                        or not 1 <= len(bounds.args) <= 3
                    ):
                        raise ValueError("turtle loops require for name in range(...)")
                    limits = [cls.number(arg, variables) for arg in bounds.args]
                    if any(type(limit) is not int for limit in limits):
                        raise ValueError("turtle range requires integer arguments")
                    for index in range(*limits):
                        yield from run(statement.body, {**variables, statement.target.id: index})
                    continue

                call = statement.value if isinstance(statement, Expr) else None
                if not isinstance(call, Call) or not isinstance(call.func, Name):
                    raise ValueError("turtle expects drawing calls")
                name = cls.aliases.get(call.func.id, call.func.id)
                if name not in cls.arity:
                    raise ValueError(f"unknown turtle command: {name}")
                count = len(call.args)
                if call.keywords or (count != cls.arity[name]
                                     and (name, count) != ("circle", 2)):
                    raise ValueError(f"incorrect arguments for turtle {name}")
                args = [cls.number(arg, variables) for arg in call.args]
                if name == "pensize" and (args[0] < 1 or args[0] != int(args[0])):
                    raise ValueError("turtle pensize must be a positive integer")
                if name == "circle" and len(args) == 2 and abs(args[1]) > 360:
                    raise ValueError("turtle circle extent must be within ±360 degrees")
                yield name, args

        yield from run(statements, {})

    @staticmethod
    def apply(code: str, focus: tuple[int, int], image: AvifImage | None,
              channels: tuple[str, ...], color: RGB) -> None:
        if image is None:
            for _ in iturtle.calls(code.strip()):
                pass
            return

        from PIL import Image, ImageDraw

        mask = Image.new("L", image.plane_dimensions["y"])
        draw = ImageDraw.Draw(mask)
        x, y = focus
        heading, stroke, down = 0, 1, True

        def move(new_x: float, new_y: float) -> None:
            nonlocal x, y
            if not all(-1e6 <= value <= 1e6 for value in (new_x, new_y)):
                raise ValueError("turtle position must be within ±1000000")
            if down:
                draw.line((round(x), round(y), round(new_x), round(new_y)),
                          fill=255, width=stroke)
            x, y = new_x, new_y

        for name, args in iturtle.calls(code.strip()):
            if name in {"forward", "backward"}:
                distance = args[0] if name == "forward" else -args[0]
                angle = radians(heading)
                move(x + distance * cos(angle), y - distance * sin(angle))
            elif name in {"left", "right"}:
                turn = args[0] if name == "left" else -args[0]
                heading = (heading + turn) % 360
            elif name == "setheading":
                heading = args[0] % 360
            elif name == "goto":
                move(*args)
            elif name in {"penup", "pendown"}:
                down = name == "pendown"
            elif name == "pensize":
                size = args[0]
                if size > max(mask.size):
                    raise ValueError("turtle pensize must be a positive pixel width within the canvas")
                stroke = int(size)
            elif name == "circle":
                radius = args[0]
                extent = args[1] if len(args) == 2 else 360
                angle = radians(heading)
                cx = x - radius * sin(angle)
                cy = y - radius * cos(angle)
                sweep = extent if radius >= 0 else -extent
                steps = max(1, round(abs(sweep) / 2))
                for step in range(1, steps + 1):
                    angle = radians(heading + sweep * step / steps)
                    move(cx + radius * sin(angle), cy + radius * cos(angle))
                heading = (heading + sweep) % 360

        bounds = mask.getbbox()
        if bounds:
            paint_color(mask.crop(bounds), bounds[:2], image, channels, color)


def resized_header(header: bytes, width: int, height: int) -> bytes:
    dimensions = {b"W": str(width).encode(
        "ascii"), b"H": str(height).encode("ascii")}
    return b" ".join(
        field[:1] + dimensions[field[:1]] if field[:1] in dimensions else field
        for field in header.split()
    )


def pad_black(image: AvifImage, size: tuple[int, int], *, left: int = 0) -> None:
    """Expand the canvas, keeping an even left offset for chroma alignment."""
    dimensions = image.plane_dimensions
    header = resized_header(image.header, *size)
    _, new_dimensions = y4m_layout(header)

    scale = 1 << (image.depth - 8)
    limited = b"XCOLORRANGE=LIMITED" in header.split()
    identity = image.cicp.rsplit("/", 1)[-1] == "0"
    black = 16 * scale if limited else 0
    planes = {}
    for channel, samples in image.planes.items():
        old_width, old_height = dimensions[channel]
        plane_width, plane_height = new_dimensions[channel]
        start_x = left if plane_width == size[0] else left // 2
        background = black if channel == "y" or identity else 128 * scale
        padded = array(samples.typecode, [background]) * (
            plane_width * plane_height
        )
        for row in range(old_height):
            source = row * old_width
            target = row * plane_width + start_x
            padded[target:target + old_width] = samples[
                source:source + old_width
            ]
        planes[channel] = padded
    image.header = header
    image.planes = planes


class ifourierview(IMOP):
    @staticmethod
    def apply(image: AvifImage) -> None:
        import numpy as np
        from PIL import Image, ImageDraw, ImageFont

        width, height = image.plane_dimensions["y"]
        panel_width, output_height = 400, max(height, 600)
        mask = Image.new("L", (panel_width, output_height))
        draw = ImageDraw.Draw(mask)
        font = ImageFont.load_default(size=12)
        title_font = ImageFont.load_default(size=14)
        # Analyze the visible luma values before any padding is added.
        luma = np.asarray(image.planes["y"], dtype=np.float64).reshape(height, width)
        luma = np.clip(luma, 0, image.maximum)
        bands = np.array_split(luma, 3, axis=0)
        frequencies = np.fft.fftshift(np.fft.fftfreq(width))
        half_width = 68
        half_height = output_height // 6 - 53

        for row, (name, band) in enumerate(zip(("Top", "Middle", "Bottom"), bands)):
            row_top = row * output_height // 3
            row_bottom = (row + 1) * output_height // 3
            center_y = (row_top + row_bottom) // 2
            top, bottom = center_y - half_height, center_y + half_height
            draw.text((12, row_top + 8), name, font=title_font, fill=255)
            if band.size:
                spectrum = np.fft.fftshift(np.fft.fft(band.mean(axis=0))) / width
                magnitude = np.abs(spectrum)
                phase = np.angle(spectrum, deg=True)
                peak = float(magnitude.max())
                phase[magnitude <= peak * 1e-10] = np.nan
            else:
                magnitude, phase, peak = (), (), 0.0

            for column, (title, values, scale) in enumerate((
                ("Magnitude", magnitude, peak or 1.0),
                ("Phase (deg)", phase, 180),
            )):
                center_x = (2 * column + 1) * panel_width // 4
                left, right = center_x - half_width, center_x + half_width
                draw.text((center_x, row_top + 30), title,
                          font=font, fill=255, anchor="mt")
                draw.line((left, center_y, right, center_y), fill=185)
                draw.line((center_x, top, center_x, bottom), fill=185)
                y_ticks = [(top, f"{scale:.4g}")]
                if column == 1:
                    y_ticks.append((bottom, "-180"))
                for y, label in y_ticks:
                    draw.line((center_x - 3, y, center_x + 3, y), fill=185)
                    draw.text((left - 3, y), label, font=font, fill=225, anchor="rm")
                for x, label in ((left, "-0.5"), (center_x, "0"), (right, "0.5")):
                    draw.line((x, center_y - 3, x, center_y + 3), fill=185)
                    draw.text((x, bottom + 6), label, font=font, fill=225, anchor="mt")
                draw.text((center_x, bottom + 23), "cycles/pixel", font=font,
                          fill=225, anchor="mt")

                points = [
                    (center_x + round(frequency * 2 * half_width),
                     center_y - round(value * half_height / scale))
                    for frequency, value in zip(frequencies, values) if isfinite(value)
                ]
                if not band.size:
                    draw.text((center_x, center_y - 10), "No image rows",
                              font=font, fill=225, anchor="mb")
                elif column == 0 and len(points) > 1:
                    draw.line(points, fill=255)
                elif points:
                    draw.point(points, fill=255)

        pad_black(image, (width + panel_width, output_height))
        identity = image.cicp.rsplit("/", 1)[-1] == "0"
        channels = tuple(image.planes)
        paint_white(mask, (width, 0), image, channels if identity else ("y",))

        # Mark the exact row where each following band begins.
        targets = color_samples(image, WHITE)
        separator = 240 * (1 << (image.depth - 8))
        targets["y"] = separator
        if identity:
            targets["u"] = targets["v"] = separator
        line = Image.new("L", (width, 1), 255)
        boundary = 0
        for band in bands[:-1]:
            boundary += band.shape[0]
            if 0 < boundary < height:
                paint_samples(line, (0, boundary), image, channels, targets)


class icrosshair(IMOP):
    @staticmethod
    def apply(radius: int, image: AvifImage | None, channels: tuple[str, ...]) -> None:
        if radius <= 0:
            raise ValueError("crosshair radius must be a positive integer")
        if image is None:
            return

        from PIL import Image, ImageDraw

        width, height = image.plane_dimensions["y"]
        mask = Image.new("L", (width, height))
        draw = ImageDraw.Draw(mask)
        center_x, center_y = (width - 1) // 2, (height - 1) // 2
        stroke = max(1, (radius + 25) // 50)
        # An outline beyond the farthest corner cannot touch the canvas.
        if radius - stroke <= hypot(width // 2, height // 2):
            draw.ellipse(
                (center_x - radius, center_y - radius,
                 center_x + radius, center_y + radius),
                outline=255, width=stroke,
            )
        draw.line((0, center_y, width - 1, center_y), fill=255,
                  width=min(stroke, height + 1))
        draw.line((center_x, 0, center_x, height - 1), fill=255,
                  width=min(stroke, width + 1))
        paint_white(mask, (0, 0), image, channels)


class iaxis(IMOP):
    @staticmethod
    def parse(argument: str) -> tuple[str, str]:
        message = "axis requires two quoted labels, X then Y"
        try:
            labels = literal_eval(f"({argument})")
        except (SyntaxError, ValueError) as exc:
            raise ValueError(message) from exc
        if (
            not isinstance(labels, tuple)
            or len(labels) != 2
            or not all(isinstance(label, str) for label in labels)
        ):
            raise ValueError(message)
        return labels

    @staticmethod
    def apply(labels: tuple[str, str], size: int, image: AvifImage,
              color: RGB = WHITE) -> int:
        from PIL import Image, ImageDraw, ImageFont

        font = ImageFont.load_default(size=size)
        label_masks = []
        measure = ImageDraw.Draw(Image.new("L", (1, 1)))
        for text in labels:
            left, top, right, bottom = measure.textbbox((0, 0), text, font=font)
            mask = Image.new("L", (max(1, right - left), max(1, bottom - top)))
            ImageDraw.Draw(mask).text((-left, -top), text, fill=255, font=font)
            label_masks.append(mask)
        x_label, y_label = label_masks
        y_label = y_label.transpose(Image.Transpose.ROTATE_90)

        dimensions = image.plane_dimensions
        width, height = dimensions["y"]
        gap = max(3, size // 3)
        left = max(y_label.width + 3 * gap, x_label.width + 2 * gap - width)
        # Preserve the original chroma sample alignment in 4:2:0 and 4:2:2.
        left += left % 2
        y_top = max(gap, (height - y_label.height) // 2)
        x_top = max(height + 2 * gap, y_top + y_label.height + gap)
        new_width, new_height = width + left, x_top + x_label.height + gap
        pad_black(image, (new_width, new_height), left=left)
        new_dimensions = image.plane_dimensions

        mask = Image.new("L", (new_width, new_height))
        draw = ImageDraw.Draw(mask)
        # Start the bottom line outside the last original chroma row.
        axis_y = height
        if any(
            plane_height < new_height
            for _, plane_height in new_dimensions.values()
        ):
            axis_y += height % 2
        draw.line((left - 1, 0, left - 1, axis_y), fill=255)
        draw.line((left - 1, axis_y, new_width - 1, axis_y), fill=255)
        x_left = max(gap, left + (width - x_label.width) // 2)
        channels = tuple(image.planes)
        paint_white(mask, (0, 0), image, channels)
        paint_color(x_label, (x_left, x_top), image, channels, color)
        paint_color(y_label, (gap, y_top), image, channels, color)
        return left


class icrop(IMOP):
    @staticmethod
    def apply(image: AvifImage, box: tuple[int, int, int, int]) -> None:
        """Crop to a box in the current pixel grid."""
        x1, y1, x2, y2 = box
        dimensions = image.plane_dimensions
        width, height = dimensions["y"]
        if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
            raise ValueError(
                f"crop box must be nonempty and fit inside {width}×{height}")

        header = resized_header(image.header, x2 - x1, y2 - y1)
        _, new_dimensions = y4m_layout(header)
        planes = {}
        for channel, samples in image.planes.items():
            plane_width, plane_height = dimensions[channel]
            new_width, new_height = new_dimensions[channel]
            # Convert luma coordinates to the sample grid for this plane.
            x_step = (width + plane_width - 1) // plane_width
            y_step = (height + plane_height - 1) // plane_height
            left, top = x1 // x_step, y1 // y_step
            cropped = array(samples.typecode)
            for row in range(top, top + new_height):
                start = row * plane_width + left
                cropped.extend(samples[start:start + new_width])
            planes[channel] = cropped

        image.header = header
        image.planes = planes

    @staticmethod
    def parse(argument: str) -> tuple[int, int, int, int]:
        try:
            x1, y1, x2, y2 = map(int, argument.split(","))
        except ValueError as exc:
            raise ValueError("crop requires four integer coordinates") from exc
        return x1, y1, x2, y2


class iresize(IMOP):
    @staticmethod
    def parse(argument: str) -> tuple[int, int]:
        try:
            width, height = map(int, argument.split(","))
        except ValueError as exc:
            raise ValueError("resize requires two integer dimensions") from exc
        if width <= 0 or height <= 0:
            raise ValueError("resize dimensions must be positive")
        return width, height

    @staticmethod
    def parse_percent(argument: str) -> int:
        message = "resize% requires an integer percentage from 1 to 999"
        try:
            percentage = int(argument)
        except ValueError as exc:
            raise ValueError(message) from exc
        if not 1 <= percentage <= 999:
            raise ValueError(message)
        return percentage

    @staticmethod
    def apply(image: AvifImage, size: tuple[int, int]) -> None:
        """Resample each plane to the requested dimensions."""
        from PIL import Image

        dimensions = image.plane_dimensions
        if size == dimensions["y"]:
            return
        header = resized_header(image.header, *size)
        _, new_dimensions = y4m_layout(header)
        planes = {}
        for channel, samples in image.planes.items():
            old_size = dimensions[channel]
            new_size = new_dimensions[channel]
            if old_size == new_size:
                planes[channel] = samples
                continue
            plane = Image.frombytes(
                "F", old_size, array("f", samples).tobytes()
            )
            resized = plane.resize(new_size, Image.Resampling.LANCZOS)
            values = array("f")
            values.frombytes(resized.tobytes())
            planes[channel] = values

        image.header = header
        image.planes = planes


class irotate(IMOP):
    @staticmethod
    def apply(
        degrees: float, image: AvifImage, channels: tuple[str, ...]
    ) -> tuple[int, int]:
        """Rotate clockwise and return the left and top padding."""
        from PIL import Image

        dimensions = image.plane_dimensions
        input_width, input_height = dimensions["y"]
        longest = max(input_width, input_height)
        side = (3 * longest + 1) // 2
        # Keep each dimension's parity so opposite margins are equal.
        output_width = side + (side - input_width) % 2
        output_height = side + (side - input_height) % 2
        header = resized_header(image.header, output_width, output_height)
        _, new_dimensions = y4m_layout(header)
        angle = radians(degrees % 360)
        cosine, sine = round(cos(angle), 15), round(sin(angle), 15)
        planes = {}

        for channel, samples in image.planes.items():
            width, height = dimensions[channel]
            new_width, new_height = new_dimensions[channel]

            if channel not in channels or angle == 0:
                padded = array(samples.typecode, [
                               0]) * (new_width * new_height)
                left = (new_width - width) // 2
                top = (new_height - height) // 2
                for row in range(height):
                    start = (top + row) * new_width + left
                    source_start = row * width
                    padded[start:start + width] = samples[
                        source_start:source_start + width
                    ]
                planes[channel] = padded
                continue

            # Pillow maps output coordinates back to the input plane.
            center_x, center_y = new_width / 2, new_height / 2
            transform = (
                cosine, sine, width / 2 - cosine * center_x - sine * center_y,
                -sine,
                cosine,
                height / 2 + sine * center_x - cosine * center_y,
            )
            plane = Image.frombytes(
                "F", (width, height), array("f", samples).tobytes()
            )
            rotated = plane.transform(
                (new_width, new_height),
                Image.Transform.AFFINE,
                transform,
                resample=Image.Resampling.BILINEAR,
                fillcolor=0,
            )
            values = array("f")
            values.frombytes(rotated.tobytes())
            planes[channel] = values

        image.header = header
        image.planes = planes
        return (
            (output_width - input_width) // 2,
            (output_height - input_height) // 2,
        )


class iwrite(IMOP):
    @staticmethod
    def apply(filetype: str, image: AvifImage | None, destination: Path) -> None:
        format_name, separator, argument = filetype.partition(",")
        if format_name == "jpeg":
            try:
                quality = int(argument)
            except ValueError as exc:
                raise ValueError(
                    "JPEG quality must be an integer from 1 to 100"
                ) from exc
            if not 1 <= quality <= 100:
                raise ValueError("JPEG quality must be an integer from 1 to 100")
            if image is not None:
                image.write_jpeg(destination.with_suffix(".jpg"), quality)
        elif separator or format_name not in {"avif", "png"}:
            raise ValueError(f"unsupported output file type: {filetype!r}")
        elif image is not None:
            if format_name == "avif":
                image.write(destination.with_suffix(".avif"))
            else:
                image.write_png(destination.with_suffix(".png"))

    @staticmethod
    def compressed(
        rank: int, image: AvifImage | None, destination: Path, *,
        report: Callable[[str], None] | None = None,
    ) -> None:
        """Save the leading singular values and vectors of the Y plane."""
        if image is None:
            if rank < 1:
                raise ValueError("rank must be a positive integer")
            return
        width, height = image.plane_dimensions["y"]
        maximum_rank = min(width, height)
        if not 1 <= rank <= maximum_rank:
            raise ValueError(f"rank must be between 1 and {maximum_rank}")

        import numpy as np

        luma = np.asarray(image.planes["y"], dtype=np.float64)
        try:
            u, singular_values, vt = np.linalg.svd(
                luma.reshape(height, width), full_matrices=False
            )
        except np.linalg.LinAlgError as exc:
            raise ValueError(f"Y-plane SVD failed: {exc}") from exc

        destination = destination.with_suffix(".npz")
        with TemporaryDirectory(dir=destination.parent) as folder:
            archive = Path(folder) / "image.npz"
            np.savez_compressed(
                archive,
                U=u[:, :rank],
                S=singular_values[:rank],
                Vt=vt[:rank, :],
            )
            archive.replace(destination)
        message = f"Wrote {destination.name} (rank {rank})."
        if report is None:
            print(message, flush=True)
        else:
            report(message)


class iselect(IMOP):
    @staticmethod
    def channels(argument: str, available: tuple[str, ...]) -> tuple[str, ...]:
        channels = tuple(argument.lower().strip())
        if not channels or len(set(channels)) != len(channels):
            raise ValueError("select expects distinct channels from y, u, v")
        if any(channel not in available for channel in channels):
            raise ValueError(
                "channel selection must use available channels: "
                f"{', '.join(available)}"
            )
        return channels


class iinc(IMOP):  # inc with value on stack
    calculate = staticmethod(operator.add)


class idec(IMOP):  # dec by value on stack
    calculate = staticmethod(operator.sub)


class imul(IMOP):  # mul by value on stack
    calculate = staticmethod(operator.mul)


class idiv(IMOP):  # div by value on stack
    calculate = staticmethod(operator.truediv)


class iblackwhite(IMOP):
    @staticmethod
    def apply(image: AvifImage) -> None:
        """Remove color and gently enhance luminance contrast."""
        import numpy as np

        scale = 1 << (image.depth - 8)
        limited = b"XCOLORRANGE=LIMITED" in image.header.split()
        black = 16 * scale if limited else 0
        white = 235 * scale if limited else image.maximum
        span = white - black
        planes = image.planes
        tones = np.clip(
            (np.asarray(planes["y"], dtype=np.float64) - black) / span, 0, 1
        )

        _, transfer, matrix = image.cicp.split("/")
        identity = matrix == "0" and "u" in planes and "v" in planes
        if identity:
            # Identity-matrix AVIF stores green, blue and red as Y, U and V.
            tones = np.zeros_like(tones)
            for channel, weight in (("y", .7152), ("u", .0722), ("v", .2126)):
                component = np.clip(
                    (np.asarray(planes[channel], dtype=np.float64) - black)
                    / span,
                    0, 1,
                )
                if transfer == "13":
                    component = np.where(
                        component <= .04045,
                        component / 12.92,
                        ((component + .055) / 1.055) ** 2.4,
                    )
                tones += weight * component
            if transfer == "13":
                tones = np.where(
                    tones <= .0031308,
                    12.92 * tones,
                    1.055 * tones ** (1 / 2.4) - .055,
                )

        # Ignore extreme pixels when estimating contrast. Blend the stretch
        # with the original tones to retain detail in shadows and highlights.
        low, high = np.percentile(tones, (1, 99))
        if high - low >= .05:
            midpoint = (low + high) / 2
            gain = min(1.25, 1 / (high - low))
            stretched = np.clip(midpoint + gain * (tones - midpoint), 0, 1)
            tones = .35 * tones + .65 * stretched

        gray = array("d")
        gray.frombytes((black + span * tones).tobytes())
        planes["y"] = gray
        for channel in ("u", "v"):
            if channel in planes:
                planes[channel] = (
                    gray[:] if identity else
                    array("d", [128 * scale]) * len(planes[channel])
                )


class iinvert(IMOP):
    @staticmethod
    def apply(image: AvifImage, channels: tuple[str, ...]) -> None:
        """Invert selected brightness or RGB samples and negate chroma."""
        scale = 1 << (image.depth - 8)
        limited = b"XCOLORRANGE=LIMITED" in image.header.split()
        identity = image.cicp.rsplit("/", 1)[-1] == "0"
        brightness_sum = (16 + 235) * scale if limited else image.maximum
        chroma_sum = 2 * 128 * scale

        for channel in channels:
            reflection = (
                brightness_sum if channel == "y" or identity else chroma_sum
            )
            image.planes[channel] = array(
                "d", (reflection - sample for sample in image.planes[channel])
            )


class bounded(IMOP):
    @staticmethod
    def apply(image: AvifImage) -> None:
        """Clip every available Y, U and V sample to the range 0–255."""
        for channel, samples in image.planes.items():
            image.planes[channel] = array(
                samples.typecode, (max(0, min(255, sample))
                                   for sample in samples)
            )


class deselect(IMOP):  # deselect
    pass


IMAGE_ANCHORS = {
    "{center}": (1, 1),
    **{
        f"{{{name}}}": (column, row)
        for column, horizontal in enumerate(("left", "center", "right"))
        for row, vertical in enumerate(("top", "center", "bottom"))
        for name in (horizontal + vertical, vertical + horizontal)
    },
}


CHANNEL_STATISTICS = {
    "{mean}": "mean",
    "{average}": "mean",
    "{min}": "min",
    "{max}": "max",
}


def channel_statistics(image: AvifImage) -> dict[str, dict[str, float]]:
    return {
        channel: {
            "mean": sum(samples) / len(samples),
            "min": min(samples),
            "max": max(samples),
        }
        for channel, samples in image.planes.items()
    }


SCALAR_OPERATORS = {
    "+": operator.add,
    "-": operator.sub,
    "*": operator.mul,
    "/": operator.truediv,
}
IMAGE_OPERATORS = {
    "inc": iinc.calculate,
    "dec": idec.calculate,
    "mul": imul.calculate,
    "div": idiv.calculate,
}


def finite(value: float) -> float:
    if not isfinite(value):
        raise ValueError("arithmetic requires finite numbers")
    return value


Matrix = tuple[tuple[float, ...], ...]
StackValue = float | str | tuple[int, int] | Matrix | isetfontsize


# Typed stand-ins allow preflight to check the stack without decoding images.
class _RuntimeInt(int):
    pass


class _RuntimeFloat(float):
    pass


class _RuntimeText(str):
    pass


class _RuntimeCoordinates(tuple):
    pass


_RUNTIME_NUMBERS = (_RuntimeInt, _RuntimeFloat)
_RUNTIME_VALUES = (*_RUNTIME_NUMBERS, _RuntimeText, _RuntimeCoordinates)


def parse_matrix(argument: str) -> Matrix:
    rows = [
        tuple(finite(float(cell))
              for cell in line.split(",")) if line.strip() else ()
        for line in argument.split(";")
    ]
    width = max(map(len, rows))
    if width == 0:
        raise ValueError("a matrix requires at least one number")
    return tuple(row + (0.0,) * (width - len(row)) for row in rows)


class ikernel(IMOP):
    @staticmethod
    def apply(matrix: Matrix, image: AvifImage,
              channels: tuple[str, ...]) -> None:
        """Convolve selected planes with the matrix using repeated edges."""
        dimensions = image.plane_dimensions
        for channel in channels:
            image.planes[channel] = ikernel.convolve(
                matrix, image.planes[channel], *dimensions[channel]
            )

    @staticmethod
    def convolve(
        matrix: Matrix, samples: array, width: int, height: int
    ) -> array:
        center_y = len(matrix) // 2
        center_x = len(matrix[0]) // 2
        weights = [
            (center_y - row, center_x - column, weight)
            for row, cells in enumerate(matrix)
            for column, weight in enumerate(cells)
            if weight
        ]
        # Compute source row offsets and columns once for each kernel entry.
        taps = [
            (
                [min(height - 1, max(0, y + dy)) * width
                 for y in range(height)],
                [min(width - 1, max(0, x + dx)) for x in range(width)],
                weight,
            )
            for dy, dx, weight in weights
        ]
        return array(
            "d",
            (
                finite(sum(samples[rows[y] + columns[x]] * weight
                           for rows, columns, weight in taps))
                for y in range(height)
                for x in range(width)
            ),
        )


class isharpen(IMOP):
    @staticmethod
    def apply(
        amount: int, image: AvifImage | None, channels: tuple[str, ...]
    ) -> None:
        """Apply signed unsharp masking with a 3×3 Gaussian kernel."""
        if not -100 <= amount <= 100:
            raise ValueError("sharpen requires an integer from -100 to 100")
        if amount == 0 or image is None:
            return

        strength = amount / 100
        gaussian = (
            (1 / 16, 2 / 16, 1 / 16),
            (2 / 16, 4 / 16, 2 / 16),
            (1 / 16, 2 / 16, 1 / 16),
        )
        dimensions = image.plane_dimensions
        for channel in channels:
            samples = image.planes[channel]
            blurred = ikernel.convolve(
                gaussian, samples, *dimensions[channel]
            )
            image.planes[channel] = array(
                "d",
                (finite(sample + strength * (sample - smooth))
                 for sample, smooth in zip(samples, blurred)),
            )


class isobel(IMOP):
    @staticmethod
    def apply(image: AvifImage, channels: tuple[str, ...]) -> None:
        """Replace selected samples with their Sobel gradient magnitudes."""
        horizontal = ((-1, 0, 1), (-2, 0, 2), (-1, 0, 1))
        vertical = ((-1, -2, -1), (0, 0, 0), (1, 2, 1))
        dimensions = image.plane_dimensions
        for channel in channels:
            samples = image.planes[channel]
            width, height = dimensions[channel]
            dx = ikernel.convolve(horizontal, samples, width, height)
            dy = ikernel.convolve(vertical, samples, width, height)
            image.planes[channel] = array(
                "d", (finite(hypot(x, y)) for x, y in zip(dx, dy))
            )


ADD_WRITE_LATER = "[add:writelater]"


def finish_stack(steps: Generator[None, None, bool]) -> bool:
    try:
        next(steps)
    except StopIteration as completed:
        return completed.value
    raise ValueError(f"{ADD_WRITE_LATER} can appear only once")


class BatchSum:
    """Keep a running sum and the last contributing stack continuation."""

    def __init__(self) -> None:
        self._planes: dict[str, array] = {}
        self._layout = None
        self._last: Generator[None, None, bool] | None = None

    def add(
        self, image: AvifImage, steps: Generator[None, None, bool]
    ) -> None:
        layout = (
            image.plane_dimensions, image.depth, image.cicp,
            b"XCOLORRANGE=LIMITED" in image.header.split(),
        )
        if self._layout is None:
            self._layout = layout
            self._planes.update(
                (channel, array("d", samples))
                for channel, samples in image.planes.items()
            )
        elif layout != self._layout:
            raise ValueError(
                f"{ADD_WRITE_LATER} requires matching dimensions and "
                "color formats"
            )
        else:
            self._planes.update({
                channel: array(
                    "d",
                    (finite(total + sample)
                     for total, sample in zip(self._planes[channel], samples)),
                )
                for channel, samples in image.planes.items()
            })
        image.planes = self._planes
        self._last = steps

    def finish(self) -> bool:
        if self._last is None:
            return False
        steps, self._last = self._last, None
        return finish_stack(steps)


def format_stack(argument: str, values: list[StackValue]) -> None:
    try:
        template = literal_eval(argument.strip())
    except (SyntaxError, ValueError) as exc:
        raise ValueError("f requires a quoted format string") from exc
    if not isinstance(template, str):
        raise ValueError("f requires a quoted format string")

    formatter = Formatter()
    fields = list(formatter.parse(template))
    count = sum(field is not None for _, field, _, _ in fields)
    if count > len(values):
        raise ValueError(f"format requires {count} stack values")
    parts = []
    arguments = values[len(values) - count:]
    operands = iter(reversed(arguments))
    for literal, field, spec, conversion in fields:
        parts.append(literal)
        if field is None:
            continue
        if field.startswith("%") and not spec and conversion is None:
            value = next(operands)
            try:
                parts.append(field % (value,))
            except TypeError as exc:
                raise ValueError(f"invalid value for {{{field}}}: {exc}") from exc
        elif field == "":
            value = formatter.convert_field(next(operands), conversion)
            try:
                parts.append(format(value, spec))
            except TypeError as exc:
                raise ValueError(f"invalid value for format field: {exc}") from exc
        else:
            raise ValueError("use automatic fields such as {}, {:.2f}, or {%.2f}")

    del values[len(values) - count:]
    result = "".join(parts)
    if any(isinstance(value, _RUNTIME_VALUES) for value in arguments):
        result = _RuntimeText(result)
    values.append(result)


@dataclass(frozen=True)
class IMOPSTACK:
    r"""Image processing stack

    Command order
      Commands run from right to left, once per image. Put the output
      command first on the command line to save the processed result.
      Use --inputtype jpeg or --inputtype png to select a folder's input
      format. Processing uses AVIF sample planes for all input formats.
      Quote commands containing parentheses, braces, semicolons or spaces.
      Semicolons at the top level separate commands, as in 'write;invert'.

    Channels
      select(y), select(uv)  Select any combination of available Y, U and V.
      deselect              Restore all available channels (the default).
      {min}, {max}, {mean}, {average}
                            Push a statistic from exactly one selected channel.
                            Statistics use the original image samples.
                            {average} is an alias for {mean}.

    Values and arithmetic
      42, -3.5              Push a number onto the value stack.
      {number}              Push the current file's one-based position in
                            the sorted list of matching inputs.
      {total}, {count}      Push the total number of matching input files.
      f"{}/{%.2f}"          Build a string dynamically from the current
                            stack values and push it onto the value stack.
                            Each field pops one value, top of stack first.
                            Use {} or {:.2f} for Python formatting, {%.2f}
                            for percent formatting, and {{ or }} for braces.
      +, -, *, /            Pop two numbers and push the result. The first
                            number popped is the right-hand operand.
      inc, dec, mul, div    Pop one number and add, subtract, multiply or
                            divide each selected sample by that number.
      bounded               Clip all channel samples to the range 0–255.

    Image operations
      sharpen(x)            Sharpen selected channels with positive values
                            or soften them with negative values. Use an
                            integer from -100 to 100. Zero leaves them alone.
      invert                Invert selected channels to make an image
                            negative. Neutral chroma stays neutral.
      blackwhite            Convert the whole image to grayscale with a
                            gentle, adaptive luminance contrast adjustment.
      sobel, scobel         Replace selected samples with their 3×3 Sobel
                            gradient magnitudes. Edges use repeated samples.
      noise(alpha)          Add zero-mean Gaussian noise to selected channels.
                            Alpha is the standard deviation in sample units
                            and must be nonnegative. Zero leaves the image
                            unchanged.
      resize(width,height)  Resample all channels with Lanczos to the exact
                            dimensions. Width and height must be positive
                            integers. The aspect ratio can change.
      resize%(n)            Scale both current dimensions to n%, using an
                            integer from 1 to 999. Round to the nearest
                            pixel with a one-pixel minimum.
      crop                  Crop to the input image's original bounds.
      crop(x1,y1,x2,y2)      Crop all channels using coordinates relative to
                            the original input. Bounds are scaled and
                            rounded after resize. Right and bottom are
                            exclusive.
      rotate(degrees)       Rotate selected channels clockwise about
                            the center.
                            Both sides grow to at least 1.5 times the longest
                            side. Opposite edges receive equal padding, filled
                            with zero in every channel. Unselected channels
                            are padded without rotating.
      flip(0), flip(1)      Flip selected channels top to bottom or
                            left to right, respectively.
      grid(x,y)             Draw vertical lines every x pixels and
                            horizontal lines every y pixels, starting at
                            the first positive offset. Pop a color name if
                            the top value is a string. Otherwise use Y=222
                            in 8-bit units. Grid respects channel selection.
      matrix(1,2;3)         Push a matrix. Commas separate columns and
                            semicolons start rows. Short rows get right-side
                            zero padding, so this pushes [[1, 2], [3, 0]].
      kernel                Pop a matrix and convolve each selected channel.
                            The kernel repeats edge samples and uses the
                            weights as supplied.

    Focus positions
      These commands push an (x,y) tuple for the current image. Bare setfocus
      pops the tuple and uses it as the drawing position. Coordinates start
      at the upper-left pixel. Edge positions sit 10% of the width or height
      inward from the corresponding outermost pixel, rounded down.

      {topleft} {topcenter} {topright} {bottomleft} {bottomcenter} {bottomright}

      Example: setfocus '{topright}' pushes the position first, then uses it.

    Labels and overlays
      matchtocolorpalette(file)
                            Match selected channels to an extracted palette.
      matchtocolorpalette(n)
                            Use the nth input's colors for later files. The
                            reference is sampled at this point in the stack.
      crosshair(n)          Draw a centered white circle of radius n pixels
                            with perpendicular axes across the full image.
                            Use a positive integer radius. Stroke width
                            is 2% of the radius, rounded to at least 1 pixel.
      axis("x name","y name")
                            Add labeled axes on black margins at the bottom
                            and left. The Y label is vertical.
      axis                  Pop the X then Y labels from the stack. Push
                            labels as quoted text, such as '"Time (s)"'.
                            Axis labels use the same font sizing as label().
      setfocus              Pop an (x,y) tuple and use it as the focus.
                            If no coordinate tuple is on top, use (0,0).
      setfocus(x,y)         Set the focus explicitly in pixels.
      fontsize(size)        Push a positive integer font size in pixels.
      fontcolorrgb(r,g,b)   Set the label and turtle color with RGB values
                            from 0 to 255. The initial color is white.
      fontcolor(color)      Set the color by name, such as navy or blue-green.
      fontcolor             Pop a color name from the value stack and use it.
      randommillerhue       Push a random Miller hue unique to this stack
                            position and shared by every image in the batch.
                            After eleven such positions, push black.
      turtle(code)          Draw in the current color from setfocus(x,y).
                            Use drawing calls separated by semicolons, e.g.
                            turtle(forward(40);right(90);forward(20)).
                            A for i in range(...) loop can repeat drawing
                            calls and use i in numeric expressions.
      label                 Pop and draw a string, number, or tuple.
      label(text)           Draw literal text on selected channels. Use the
                            font size at the top of the stack if present,
                            otherwise reuse the current size (initially 12).
                            The baseline starts at (x, y + size). Skip the
                            entire label if it extends past the right edge.

    Batch operations
      [add:writelater]      Add the current Y, U and V samples of each image
                            to one running sum. The dimensions and color
                            formats must match. The stack pauses here for
                            each image and resumes once on the completed
                            sum. A write command saves one file named after
                            the last contributing image.
      To average a batch in which every matching image contributes:
        'write(avif)' div '{count}' '[add:writelater]'

    Output
      write                 Save an AVIF image in the output folder.
      write(avif), write(png)
                            Save processed images in the output folder.
                            Without an output command, no files are saved.
      write(jpeg,quality)    Save a JPEG image with integer quality 1–100.
      writecompressed(n)    Save the current Y plane's top n SVD components
                            in a compressed .npz as U, S and Vt. Reconstruct
                            Y with (U * S) @ Vt. Rank n must be between 1
                            and the smaller image dimension.

    Example
      python rpnimgstacker.py --input input --output output \
        'write(avif)' dec '{min}' 'select(y)'
    """

    commands: tuple[str, ...]
    fourier_view: bool = False
    report_write: Callable[[str], None] | None = None
    _palettes: dict[Path | int, dict] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )

    @cached_property
    def _miller_hues_by_position(self) -> dict[int, str]:
        """Choose one sequence of hues for the batch in execution order."""
        available = list(ifontcolor.miller_hues)
        choices = {}
        for position, token in enumerate(reversed(self.commands), 1):
            if token == "randommillerhue":
                hue = "black"
                if available:
                    hue = random.choice(tuple(available))
                    available.remove(hue)
                choices[position] = hue
        return choices

    def _match_colors(
        self, argument: str, position: int, image_number: int, image_count: int,
        image: AvifImage | None, channels: tuple[str, ...],
    ) -> None:
        argument = argument.strip()
        if argument.startswith(('"', "'")):
            try:
                argument = literal_eval(argument)
            except (SyntaxError, ValueError) as exc:
                raise ValueError("expected a palette filename or file number") from exc
        if not isinstance(argument, str) or not argument:
            raise ValueError("expected a palette filename or file number")

        try:
            reference_number = int(argument)
        except ValueError:
            path = Path(argument)
            if path not in self._palettes:
                self._palettes[path] = read_palette(path)
            profile = self._palettes[path]
        else:
            if not 1 <= reference_number <= image_count:
                raise ValueError(f"reference file number must be between 1 and {image_count}")
            if image is None:
                return
            if image_number <= reference_number:
                if image_number == reference_number:
                    self._palettes[position] = image_profile(image)
                return
            if position not in self._palettes:
                raise ValueError(f"reference file number {reference_number} was unavailable")
            profile = self._palettes[position]
        if image is not None:
            match_palette(image, profile, channels)

    def validate(self, image_count: int) -> None:
        steps = self._steps(None, Path(), None, image_count, 1)
        # Validate both sides of the optional batch-reduction step.
        if next(steps, False) is None:
            finish_stack(steps)

    def process(
        self,
        image: AvifImage,
        destination: Path,
        statistics: dict[str, dict[str, float]] | None = None,
        *,
        image_count: int = 1,
        image_number: int = 1,
        batch_sum: BatchSum | None = None,
    ) -> bool:
        steps = self._steps(
            image, destination, statistics, image_count, image_number
        )
        try:
            next(steps)
        except StopIteration as completed:
            return completed.value
        if batch_sum is None:
            return finish_stack(steps)
        batch_sum.add(image, steps)
        return False

    def _steps(
        self,
        image: AvifImage | None,
        destination: Path,
        statistics: dict[str, dict[str, float]] | None,
        image_count: int,
        image_number: int,
    ) -> Generator[None, None, bool]:
        if (
            image is not None and statistics is None
            and not CHANNEL_STATISTICS.keys().isdisjoint(self.commands)
        ):
            statistics = channel_statistics(image)
        original_box = (
            (0, 0, *image.plane_dimensions["y"]) if image is not None else None
        )
        offset_x = offset_y = Fraction(0)
        scale_x = scale_y = Fraction(1)
        all_channels = tuple(image.planes) if image is not None else ("y", "u", "v")
        channels = all_channels
        values: list[StackValue] = []
        focus = (0, 0)
        font_size = 12
        font_color = WHITE

        for position, token in enumerate(reversed(self.commands), 1):
            try:
                if token.startswith("select(") and token.endswith(")"):
                    channels = iselect.channels(token[7:-1], all_channels)
                elif token in {"deselect", "deselect()"}:
                    channels = all_channels
                elif token == ADD_WRITE_LATER:
                    yield
                elif token in {"{total}", "{count}"}:
                    values.append(image_count if image is not None else max(1, image_count))
                elif token == "{number}":
                    values.append(image_number if image is not None else _RuntimeInt(1))
                elif token in IMAGE_ANCHORS:
                    if image is None:
                        values.append(_RuntimeCoordinates((0, 0)))
                        continue
                    width, height = image.plane_dimensions["y"]
                    column, row = IMAGE_ANCHORS[token]
                    x_positions = width // 10, width // 2, width - 1 - width // 10
                    y_positions = height // 10, height // 2, height - 1 - height // 10
                    values.append((x_positions[column], y_positions[row]))
                elif token.startswith(('f"', "f'")):
                    format_stack(token[1:], values)
                elif token in CHANNEL_STATISTICS:
                    if len(channels) != 1:
                        raise ValueError(
                            "exactly one channel must be selected")
                    statistic = CHANNEL_STATISTICS[token]
                    if statistics is not None:
                        values.append(statistics[channels[0]][statistic])
                    else:
                        values.append(_RuntimeFloat(1) if statistic == "mean"
                                      else _RuntimeInt(1))
                elif token.startswith("noise(") and token.endswith(")"):
                    inoise.apply(float(token[6:-1]), image, channels)
                elif token.startswith("grid(") and token.endswith(")"):
                    color = values[-1] if values else None
                    if isinstance(color, str):
                        values.pop()
                        name = None if isinstance(color, _RuntimeText) else color
                        igrid.apply(token[5:-1], image, channels, name)
                    else:
                        igrid.apply(token[5:-1], image, channels)
                elif token.startswith("matchtocolorpalette(") and token.endswith(")"):
                    self._match_colors(
                        token[20:-1], position, image_number, image_count,
                        image, channels,
                    )
                elif token.startswith("crosshair(") and token.endswith(")"):
                    icrosshair.apply(int(token[10:-1]), image, channels)
                elif token == "axis" or (
                    token.startswith("axis(") and token.endswith(")")
                ):
                    if token == "axis":
                        if len(values) < 2:
                            raise ValueError("axis requires two labels on the stack")
                        x_label, y_label = values[-1], values[-2]
                        if not isinstance(x_label, str) or not isinstance(y_label, str):
                            raise ValueError("axis requires two text labels on the stack")
                        del values[-2:]
                        labels = x_label, y_label
                    else:
                        labels = iaxis.parse(token[5:-1].strip())

                    size = values[-1] if values else None
                    if isinstance(size, isetfontsize):
                        values.pop()
                        font_size = size.size
                    if image is not None:
                        offset_x += iaxis.apply(labels, font_size, image, font_color)
                elif token == "crop" or (
                    token.startswith("crop(") and token.endswith(")")
                ):
                    box = original_box if token in {
                        "crop", "crop()"} else icrop.parse(token[5:-1])
                    if image is None:
                        if box is not None and (box[0] >= box[2] or box[1] >= box[3]):
                            raise ValueError("crop box must be nonempty")
                        continue
                    assert box is not None
                    x1, y1, x2, y2 = box
                    left = round(offset_x + x1 * scale_x)
                    top = round(offset_y + y1 * scale_y)
                    right = round(offset_x + x2 * scale_x)
                    bottom = round(offset_y + y2 * scale_y)
                    icrop.apply(image, (left, top, right, bottom))
                    offset_x -= left
                    offset_y -= top
                elif token.startswith(("resize(", "resize%(")) and token.endswith(")"):
                    name, argument = token[:-1].split("(", 1)
                    size = (iresize.parse_percent(argument) if name == "resize%"
                            else iresize.parse(argument))
                    if image is None:
                        continue
                    old_width, old_height = image.plane_dimensions["y"]
                    if isinstance(size, int):
                        width = max(1, (old_width * size + 50) // 100)
                        height = max(1, (old_height * size + 50) // 100)
                    else:
                        width, height = size
                    iresize.apply(image, (width, height))
                    ratio_x, ratio_y = (
                        Fraction(width, old_width),
                        Fraction(height, old_height),
                    )
                    offset_x *= ratio_x
                    offset_y *= ratio_y
                    scale_x *= ratio_x
                    scale_y *= ratio_y
                elif token.startswith("rotate(") and token.endswith(")"):
                    degrees = finite(float(token[7:-1]))
                    if image is None:
                        continue
                    pad_x, pad_y = irotate.apply(degrees, image, channels)
                    offset_x += pad_x
                    offset_y += pad_y
                elif token.startswith("flip(") and token.endswith(")"):
                    iflip.apply(token[5:-1], image, channels)
                elif token.startswith("fontsize(") and token.endswith(")"):
                    values.append(isetfontsize(int(token[9:-1])))
                elif token == "setfocus":
                    coordinates = values[-1] if values else None
                    focus = (0, 0)
                    if (
                        isinstance(coordinates, tuple)
                        and len(coordinates) == 2
                        and all(isinstance(value, int) for value in coordinates)
                    ):
                        values.pop()
                        focus = coordinates
                elif token.startswith("setfocus(") and token.endswith(")"):
                    focus = isetfocus.parse(token[9:-1])
                elif token.startswith("fontcolorrgb(") and token.endswith(")"):
                    font_color = ifontcolor.rgb(token[13:-1])
                elif token == "randommillerhue":
                    values.append(
                        self._miller_hues_by_position[position] if image is not None
                        else _RuntimeText("red")
                    )
                elif token == "fontcolor":
                    if not values or not isinstance(values[-1], str):
                        raise ValueError("fontcolor requires a color name on the stack")
                    color = values.pop()
                    if not isinstance(color, _RuntimeText):
                        font_color = ifontcolor.named(color)
                elif token.startswith("fontcolor(") and token.endswith(")"):
                    font_color = ifontcolor.named(token[10:-1])
                elif token.startswith("turtle(") and token.endswith(")"):
                    iturtle.apply(token[7:-1], focus, image, channels, font_color)
                elif token == "label" or (
                    token.startswith("label(") and token.endswith(")")
                ):
                    if token == "label":
                        if not values or not isinstance(values[-1], (str, int, float, tuple)):
                            raise ValueError(
                                "label requires a string, number, or tuple on the stack"
                            )
                        text = str(values.pop())
                    else:
                        text = token[6:-1]
                    size = values[-1] if values else None
                    if isinstance(size, isetfontsize):
                        values.pop()
                        font_size = size.size
                    if image is not None:
                        ilabel.apply(text, focus, font_size, image, channels, font_color)
                elif token.startswith("matrix(") and token.endswith(")"):
                    values.append(parse_matrix(token[7:-1]))
                elif token in {"invert", "invert()"}:
                    if image is not None:
                        iinvert.apply(image, channels)
                elif token in {"blackwhite", "blackwhite()"}:
                    if image is not None:
                        iblackwhite.apply(image)
                elif token.startswith("sharpen(") and token.endswith(")"):
                    try:
                        amount = int(token[8:-1])
                    except ValueError as exc:
                        raise ValueError(
                            "sharpen requires an integer from -100 to 100"
                        ) from exc
                    isharpen.apply(amount, image, channels)
                elif token in {"sobel", "sobel()", "scobel", "scobel()"}:
                    if image is not None:
                        isobel.apply(image, channels)
                elif token in {"kernel", "kernel()"}:
                    matrix = values.pop() if values else None
                    if (
                        not isinstance(matrix, tuple) or not matrix
                        or not isinstance(matrix[0], tuple)
                    ):
                        raise ValueError("a matrix is required on the stack")
                    if image is not None:
                        ikernel.apply(matrix, image, channels)
                elif token in SCALAR_OPERATORS:
                    if len(values) < 2:
                        raise ValueError(
                            "two values are required on the stack")
                    right = values.pop()
                    left = values.pop()
                    if (
                        not isinstance(left, (int, float))
                        or not isinstance(right, (int, float))
                    ):
                        raise ValueError("operator requires two numbers")
                    if isinstance(left, _RUNTIME_NUMBERS) or isinstance(right, _RUNTIME_NUMBERS):
                        if token == "/" and right == 0:
                            raise ValueError("division by zero")
                        integer = token != "/" and isinstance(left, int) and isinstance(right, int)
                        values.append(_RuntimeInt(1) if integer else _RuntimeFloat(1))
                    else:
                        values.append(finite(SCALAR_OPERATORS[token](left, right)))
                elif token.removesuffix("()") in IMAGE_OPERATORS:
                    if not values:
                        raise ValueError("a value is required on the stack")
                    value = values.pop()
                    if not isinstance(value, (int, float)):
                        raise ValueError("operation requires a number")
                    operator_name = token.removesuffix("()")
                    if image is None:
                        if operator_name == "div" and value == 0:
                            raise ValueError("division by zero")
                        continue
                    calculate = IMAGE_OPERATORS[operator_name]
                    for channel in channels:
                        image.planes[channel] = array(
                            "d", (finite(calculate(sample, value))
                                  for sample in image.planes[channel])
                        )
                elif token in {"bounded", "bounded()"}:
                    if image is not None:
                        bounded.apply(image)
                elif token == "write" or (
                    token.startswith(("write(", "writecompressed("))
                    and token.endswith(")")
                ):
                    if position != len(self.commands):
                        raise ValueError(
                            "output must be at the bottom of the command stack"
                        )
                    if token == "write":
                        name, argument = "write", "avif"
                    else:
                        name, argument = token[:-1].split("(", 1)
                    if name == "writecompressed":
                        iwrite.compressed(
                            int(argument), image, destination,
                            report=self.report_write,
                        )
                    else:
                        if self.fourier_view and image is not None:
                            ifourierview.apply(image)
                        iwrite.apply(argument, image, destination)
                    return True
                elif token.startswith(('"', "'")):
                    try:
                        text = literal_eval(token)
                    except (SyntaxError, ValueError) as exc:
                        raise ValueError("expected a quoted text value") from exc
                    if not isinstance(text, str):
                        raise ValueError("expected a quoted text value")
                    values.append(text)
                else:
                    try:
                        value = float(token)
                    except ValueError as exc:
                        raise ValueError("unknown command") from exc
                    values.append(finite(value))
            except (ArithmeticError, ValueError) as exc:
                raise ValueError(f"{token}: {exc}") from exc

        return False
