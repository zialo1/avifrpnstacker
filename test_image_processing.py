# Copyright © 2026 Aha80
# SPDX-License-Identifier: Python-2.0.1
#
# This file is part of rpnimgstacker. See COPYING for the license terms.

"""CLI tests for the supported AVIF workflow."""

from array import array
import ast
from datetime import date
from importlib import import_module
import json
from pathlib import Path
from shutil import which
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
import unittest

from avif_image import AvifImage

__version__ = ("0.1.0", "2026-12-04")


PROJECT = Path(__file__).resolve().parent


class VersionTests(unittest.TestCase):
    def test_version_matches_all_modules_and_project_metadata(self):
        release, released_on = __version__
        self.assertEqual(date.fromisoformat(
            released_on).isoformat(), released_on)
        with (PROJECT / "pyproject.toml").open("rb") as config:
            self.assertEqual(tomllib.load(config)[
                             "project"]["version"], release)

        for path in sorted(PROJECT.glob("*.py")):
            with self.subTest(module=path.stem):
                tree = ast.parse(path.read_text(encoding="utf-8"))
                declarations = [
                    node for node in tree.body
                    if isinstance(node, ast.Assign) and any(
                        isinstance(
                            target, ast.Name) and target.id == "__version__"
                        for target in node.targets
                    )
                ]
                self.assertEqual(len(declarations), 1)
                self.assertEqual(ast.literal_eval(
                    declarations[0].value), __version__)
                module = import_module(path.stem)
                self.assertEqual(module.__version__, __version__)


class SamplePackingTests(unittest.TestCase):
    def test_bulk_packing_matches_scalar_clipping_and_rounding(self):
        from io import BytesIO

        from avif_image import write_samples

        cases = (
            (8, array("B", [0, 128, 255])),
            (10, array("H", [0, 512, 1023])),
            (12, array("H", [0, 4095, 65535])),
            (8, array("h", [-7, 80, 300])),
            (8, array("f", [-2, 0.5, 1.5, 2.5, 254.5, 300])),
            (8, array("f", [0.5, 1.5, 254.5])),
            (8, array("d", [20, float("nan"), 30])),
            (10, array("d", [float("-inf"), float("nan"), 512.5,
                             513.5, 1022.5, float("inf")])),
        )
        for depth, samples in cases:
            with self.subTest(depth=depth, typecode=samples.typecode):
                original = samples.tobytes()
                output = BytesIO()
                write_samples(output, samples, depth)
                maximum = (1 << depth) - 1
                expected = b"".join(
                    round(min(maximum, max(0, value))).to_bytes(
                        1 if depth == 8 else 2, "little"
                    )
                    for value in samples
                )
                self.assertEqual(output.getvalue(), expected)
                self.assertEqual(samples.tobytes(), original)


    def test_in_range_planes_skip_clipping(self):
        from io import BytesIO
        from unittest.mock import patch

        from avif_image import write_samples

        with patch("numpy.clip") as clip:
            write_samples(BytesIO(), array("H", [0, 1023]), 10)
            write_samples(BytesIO(), array("d", [1.5, 1022.5]), 10)
        clip.assert_not_called()


class StackHelpTests(unittest.TestCase):
    def test_stack_help_lists_every_named_color(self):
        import re

        from operations import ifontcolor

        result = subprocess.run(
            [sys.executable, "-B", PROJECT / "rpnimgstacker.py",
             "--help-with-stack"],
            check=True, capture_output=True, text=True,
        )
        _, listing = result.stdout.split("Named colors for fontcolor(color)\n")
        other_colors, attribution, *hue_rows = map(str.strip, listing.splitlines())
        self.assertEqual(other_colors.split(", "), [
            "black", "brown", "coal", "cyan", "magenta", "navy", "olive", "silver",
            "violet", "white",
        ])
        self.assertIn("Edith Jeanblanc Miller (1902–1972)", attribution)
        self.assertEqual(len(hue_rows), 4)
        hues = {}
        for row, expected_count in zip(hue_rows, (3, 3, 3, 2), strict=True):
            self.assertTrue(row.startswith("millerhue: "))
            entries = re.findall(r"([a-z-]+) \((\d+),(\d+),(\d+)\)", row)
            self.assertEqual(len(entries), expected_count)
            for name, red, green, blue in entries:
                self.assertNotIn(name, hues)
                hues[name] = tuple(map(int, (red, green, blue)))
        self.assertEqual(hues, ifontcolor.miller_hues)

    def test_setfocus_uses_current_image_center_and_consumes_the_tuple(self):
        from unittest.mock import patch

        from operations import IMOPSTACK

        image = AvifImage(
            b"YUV4MPEG2 W4 H3 F25:1 Ip Cmono XCOLORRANGE=FULL", 8,
            {"y": array("B", [0]) * 12}, "1/13/1",
        )
        stack = IMOPSTACK((
            "label(matrix)", "setfocus", "matrix(1;2)", "setfocus(3,2)",
            "label(reset)", "setfocus", "label(center)", "setfocus",
            "{center}", "label(bottom)", "setfocus", "{centerbottom}",
            "label(top)", "setfocus", "{centertop}", "resize(7,20)",
        ))
        with patch("operations.ilabel.apply") as draw:
            stack.process(image, Path("unused.avif"))
        self.assertEqual(
            [call.args[:2] for call in draw.call_args_list],
            [("top", (3, 2)), ("bottom", (3, 17)), ("center", (3, 10)),
             ("reset", (0, 0)), ("matrix", (0, 0))],
        )

    def test_label_converts_numbers_and_tuples_to_strings(self):
        from unittest.mock import patch

        from operations import IMOPSTACK

        image = AvifImage(
            b"YUV4MPEG2 W4 H2 F25:1 Ip Cmono XCOLORRANGE=FULL", 8,
            {"y": array("B", [0]) * 8}, "1/13/1",
        )
        stack = IMOPSTACK(("label", "{center}", "label", "{number}", "label", "2.5"))
        stack.validate(image_count=3)
        with patch("operations.ilabel.apply") as draw:
            stack.process(image, Path("unused.avif"), image_number=3, image_count=3)
        self.assertEqual([call.args[0] for call in draw.call_args_list],
                         ["2.5", "3", "(2, 1)"])

    def test_edge_and_corner_positions_allow_both_word_orders(self):
        from unittest.mock import patch

        from operations import IMOPSTACK

        image = AvifImage(
            b"YUV4MPEG2 W30 H20 F25:1 Ip Cmono XCOLORRANGE=FULL", 8,
            {"y": array("B", [0]) * 600}, "1/13/1",
        )
        positions = {"center": (15, 10)}
        for horizontal, x in (("left", 3), ("center", 15), ("right", 26)):
            for vertical, y in (("top", 2), ("center", 10), ("bottom", 17)):
                positions[horizontal + vertical] = (x, y)
                positions[vertical + horizontal] = (x, y)

        commands = tuple(
            command
            for name in positions
            for command in (f"label({name})", "setfocus", f"{{{name}}}")
        )
        with patch("operations.ilabel.apply") as draw:
            IMOPSTACK(commands).process(image, Path("unused.avif"))
        self.assertEqual(
            {call.args[0]: call.args[1] for call in draw.call_args_list},
            positions,
        )
        for name in ("middle", "middletop", "left", "right", "top", "bottom"):
            with self.subTest(removed=name):
                with self.assertRaisesRegex(ValueError, "unknown command"):
                    IMOPSTACK((f"{{{name}}}",)).process(image, Path("unused.avif"))

    def test_random_miller_hues_are_unique_and_shared_by_the_batch(self):
        from unittest.mock import patch

        from operations import IMOPSTACK, ifontcolor

        image = AvifImage(
            b"YUV4MPEG2 W1 H1 F25:1 Ip Cmono XCOLORRANGE=FULL", 8,
            {"y": array("B", [0])}, "1/13/1",
        )
        stack = IMOPSTACK(("label", "randommillerhue") * 13)
        batch_names = []
        for file_number in (1, 2):
            with self.subTest(file_number=file_number):
                with patch("operations.ilabel.apply") as draw:
                    stack.process(image, Path("unused.avif"),
                                  image_count=2, image_number=file_number)
                names = [call.args[0] for call in draw.call_args_list]
                self.assertEqual(set(names[:11]), set(ifontcolor.miller_hues))
                self.assertEqual(names[11:], ["black", "black"])
                batch_names.append(names)
        self.assertEqual(batch_names[0], batch_names[1])

    def test_random_miller_hue_feeds_bare_fontcolor(self):
        from unittest.mock import patch

        from operations import IMOPSTACK, ifontcolor

        image = AvifImage(
            b"YUV4MPEG2 W4 H1 F25:1 Ip C444 XCOLORRANGE=FULL", 8,
            {channel: array("B", [0]) * 4 for channel in ("y", "u", "v")},
            "1/13/0",
        )
        stack = IMOPSTACK(("turtle(forward(3))", "fontcolor", "randommillerhue"))
        with patch("operations.random.choice", return_value="blue-green") as pick:
            stack.process(image, Path("unused.avif"))
        self.assertEqual(set(pick.call_args.args[0]), {
            "red", "red-orange", "yellow-orange", "yellow", "yellow-green",
            "green", "blue-green", "turquoise", "blue", "purple", "red-purple",
        })
        self.assertEqual([image.planes[channel][0] for channel in ("y", "u", "v")],
                         [132, 116, 0])
        with self.assertRaisesRegex(ValueError, "unknown font color"):
            ifontcolor.named("teal")
        with self.assertRaisesRegex(ValueError, "requires a color name on the stack"):
            IMOPSTACK(("fontcolor", "12")).process(image, Path("unused.avif"))


@unittest.skipUnless(
    which("avifenc") and which(
        "avifdec"), "requires libavif's avifenc and avifdec"
)
class ImageProcessingFeatureTests(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.inputs = self.root / "input"
        self.outputs = self.root / "output"
        self.inputs.mkdir()
        self.outputs.mkdir()

    def make_input(self, name, width=16, height=12):
        image = self.inputs / name
        image.parent.mkdir(parents=True, exist_ok=True)
        y4m = self.root / "fixture.y4m"
        y4m.write_bytes(
            (f"YUV4MPEG2 W{width} H{height} F25:1 Ip C444 "
             "XCOLORRANGE=FULL\nFRAME\n").encode()
            + bytes([160]) * (width * height)
            + bytes([128]) * (2 * width * height)
        )
        subprocess.run(
            ["avifenc", "-q", "100", y4m, image],
            check=True,
            capture_output=True,
        )
        return image

    def run_stack(self, *operations, input_dir=None, input_type=None, options=()):
        command = [
            sys.executable, "-B", PROJECT / "rpnimgstacker.py",
            "--input", input_dir if input_dir is not None else self.inputs,
            "--output", self.outputs,
        ]
        if input_type is not None:
            command.extend(["--inputtype", input_type])
        # The tests list execution order. The CLI takes the bottom command
        # first.
        command.extend(options)
        command.extend(reversed(operations))
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def assert_avif(self, relative_path, dimensions=None):
        image = self.root / relative_path
        self.assertTrue(image.is_file(),
                        f"Expected output file: {relative_path}")
        decoded = self.root / "decoded.y4m"
        result = subprocess.run(
            ["avifdec", image, decoded], capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        if dimensions is not None:
            with decoded.open("rb") as stream:
                header = stream.readline()
            fields = {field[:1]: field[1:] for field in header.split()[1:]}
            self.assertEqual(
                (int(fields[b"W"]), int(fields[b"H"])), dimensions)

    def test_png_folder_mode_processes_both_extension_cases(self):
        from PIL import Image

        for name in ("first.PNG", "second.png"):
            Image.new("L", (12, 8), 160).save(self.inputs / name)
        self.make_input("ignored.avif")

        self.assertEqual(self.run_stack("invert", "write", input_type="png"),
                         "Wrote 2 files.\n")
        self.assertEqual({path.name for path in self.outputs.iterdir()},
                         {"first.avif", "second.avif"})
        for name in ("first.avif", "second.avif"):
            image = AvifImage.read(self.outputs / name)
            self.assertEqual(image.plane_dimensions["y"], (12, 8))
            self.assertEqual(set(image.planes["y"]), {95})

    def test_inputfile_converts_a_png_to_avif_before_the_stack_runs(self):
        from PIL import Image

        source = self.inputs / "one.PNG"
        png = Image.new("RGBA", (8, 6), (255, 0, 0, 255))
        png.paste((255, 255, 255, 0), (0, 0, 4, 6))
        png.save(source)
        png.save(self.inputs / "other.png")

        result = subprocess.run(
            [sys.executable, "-B", PROJECT / "rpnimgstacker.py",
             "--inputfile", source, "--output", self.outputs, "write", "invert"],
            check=True, capture_output=True, text=True,
        )
        self.assertEqual(result.stdout, "Wrote 1 file.\n")
        self.assertEqual([path.name for path in self.outputs.iterdir()], ["one.avif"])
        image = AvifImage.read(self.outputs / "one.avif")
        self.assertEqual(image.plane_dimensions["y"], (8, 6))
        self.assertEqual(image.planes["y"][0], 255)
        self.assertLess(image.planes["y"][7], 240)

    def test_inputfile_infers_jpeg_and_only_processes_the_named_file(self):
        from PIL import Image

        source = self.inputs / "one.JPG"
        for name in (source.name, "other.jpg"):
            Image.new("RGB", (16, 12), "red").save(self.inputs / name)
        command = [
            sys.executable, "-B", PROJECT / "rpnimgstacker.py",
            "--inputfile", source,
        ]
        result = subprocess.run(
            [*command, "write(png)"], capture_output=True, text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--output is required", result.stderr)

        result = subprocess.run(
            [*command, "--output", self.outputs, "write(png)"],
            check=True, capture_output=True, text=True,
        )
        self.assertEqual(result.stdout, "Wrote 1 file.\n")
        self.assertEqual([path.name for path in self.outputs.iterdir()], ["one.png"])
        with Image.open(self.outputs / "one.png") as output:
            self.assertEqual(output.size, (16, 12))

    def test_resize_percent_uses_current_dimensions_and_rounds_to_pixels(self):
        self.make_input("scaled.avif", 30, 20)
        for resize, expected in (
            ("resize%(20)", (6, 4)),
            ("resize%(50)", (6, 4)),
            ("resize%(1)", (1, 1)),
            ("resize%(999)", (110, 70)),
        ):
            with self.subTest(resize=resize):
                if resize == "resize%(20)":
                    self.run_stack(resize, "write")
                else:
                    self.run_stack("resize(11,7)", resize, "write")
                self.assert_avif("output/scaled.avif", expected)

    def test_resize_percent_rejects_invalid_percentages_during_preflight(self):
        from operations import IMOPSTACK

        for percentage in ("0", "1000", "1.5"):
            with self.subTest(percentage=percentage):
                stack = IMOPSTACK((f"resize%({percentage})",))
                with self.assertRaisesRegex(ValueError, "integer percentage from 1 to 999"):
                    stack.validate(1)

    def test_process_jpeg_inputs_and_write_avif_or_png(self):
        from PIL import Image

        Image.new("L", (16, 12), 160).save(self.inputs / "first.JPG")
        orientation = Image.Exif()
        orientation[274] = 6
        Image.new("RGB", (12, 16), (160, 160, 160)).save(
            self.inputs / "second.jpeg", exif=orientation
        )

        self.run_stack("write(avif)", input_type="jpeg")
        for name in ("first", "second"):
            with self.subTest(name=name):
                self.assert_avif(f"output/{name}.avif", (16, 12))

        self.run_stack("grid(1,12)", "write(png)", input_type="jpg")
        for name in ("first", "second"):
            with self.subTest(name=name):
                with Image.open(self.outputs / f"{name}.png") as result:
                    self.assertEqual(result.format, "PNG")
                    self.assertEqual(result.size, (16, 12))
                    luma = result.convert("L")
                    self.assertLess(luma.getpixel((0, 0)),
                                    luma.getpixel((1, 0)))

    def test_write_jpeg_uses_quality_and_rejects_out_of_range_values(self):
        from PIL import Image

        self.make_input("quality.avif")
        destination = self.outputs / "quality.jpg"
        self.run_stack("write(jpeg,1)")
        with Image.open(destination) as output:
            self.assertEqual(output.format, "JPEG")
            self.assertEqual(output.size, (16, 12))
            low_quality = output.quantization[0]
        self.run_stack("write(jpeg,100)")
        with Image.open(destination) as output:
            self.assertLess(sum(output.quantization[0]), sum(low_quality))

        valid_output = destination.read_bytes()
        for quality in ("0", "101", "90.5"):
            with self.subTest(quality=quality):
                result = subprocess.run(
                    [sys.executable, "-B", PROJECT / "rpnimgstacker.py",
                     "--input", self.inputs, "--output", self.outputs,
                     f"write(jpeg,{quality})"],
                    capture_output=True, text=True,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("JPEG quality must be an integer from 1 to 100", result.stderr)
                self.assertEqual(destination.read_bytes(), valid_output)

    def test_file_numbers_format_into_labels_and_write_with_bare_commands(self):
        for name in ("z.avif", "a.avif"):
            self.make_input(name, 80, 22)
        (self.inputs / "ignored.txt").touch()

        self.run_stack("{total}", "{number}", 'f"{}/{%.2f}"', "label", "write")
        self.assertEqual(
            {path.name for path in self.outputs.iterdir()}, {"a.avif", "z.avif"}
        )
        actual = {
            name: AvifImage.read(self.outputs / name).planes
            for name in ("a.avif", "z.avif")
        }
        self.run_stack("label(1/2.00)", "write(avif)")
        self.assertEqual(actual["a.avif"], AvifImage.read(self.outputs / "a.avif").planes)
        self.run_stack("label(2/2.00)", "write(avif)")
        self.assertEqual(actual["z.avif"], AvifImage.read(self.outputs / "z.avif").planes)

    def test_format_stack_accepts_python_specs_and_escaped_braces(self):
        from operations import format_stack

        values = ["kept", 4.567, "image"]
        format_stack('"{{{!s}}} {:.2f}"', values)
        self.assertEqual(values, ["kept", "{image} 4.57"])
        format_stack('"{{literal}}"', values)
        self.assertEqual(values, ["kept", "{image} 4.57", "{literal}"])
        with self.assertRaisesRegex(ValueError, "requires 4 stack values"):
            format_stack('"{}{}{}{}"', values)
        self.assertEqual(values, ["kept", "{image} 4.57", "{literal}"])

    def test_font_colors_apply_to_turtle_and_label(self):
        from PIL import Image

        self.make_input("drawing.avif", 100, 65)
        self.run_stack(
            "fontcolor(navy)", "setfocus(4,5)",
            "turtle(forward(15);penup();forward(10);pendown();right(90);forward(10))",
            "fontcolorrgb(255,0,0)", "setfocus(4,26)", "label(RED)", "write(png)",
        )
        with Image.open(self.outputs / "drawing.png") as output:
            rgb = output.convert("RGB")
            for point in ((10, 5), (29, 10)):
                red, green, blue = rgb.getpixel(point)
                self.assertGreater(blue, max(red, green) + 100)
            red, green, blue = rgb.getpixel((24, 5))
            self.assertLess(max(red, green, blue) - min(red, green, blue), 5)
            label_bytes = rgb.crop((4, 26, 38, 44)).tobytes()
            self.assertTrue(any(
                red > max(green, blue) + 150
                for red, green, blue in zip(
                    label_bytes[0::3], label_bytes[1::3], label_bytes[2::3]
                )
            ))

    def test_turtle_loop_uses_the_index_to_draw_lines(self):
        source = self.make_input("turtle-loop.avif", 12, 8)
        self.run_stack(
            'turtle(for i in range(1, 4): penup(); goto(1, 2*i); pendown(); forward(i))',
            "write",
        )
        image = AvifImage.read(self.outputs / source.name)
        luma = image.planes["y"]
        for index in range(1, 4):
            start = 2 * index * 12
            self.assertEqual(list(luma[start + 1:start + index + 2]),
                             [255] * (index + 1))
            self.assertEqual(luma[start + index + 2], 160)

    def test_turtle_rejects_non_drawing_code_without_painting(self):
        from operations import IMOPSTACK

        source = self.make_input("drawing.avif")
        image = AvifImage.read(source)
        original = image.planes.copy()
        stack = IMOPSTACK(("turtle(forward(4);open('example'))",))
        with self.assertRaisesRegex(ValueError, "unknown turtle command"):
            stack.process(image, self.outputs / source.name)
        self.assertEqual(image.planes, original)

    def test_extract_and_match_saved_color_palette(self):
        from PIL import Image

        source = self.root / "reference.png"
        reference = Image.new("RGBA", (4, 3), (255, 0, 0, 255))
        reference.putpixel((0, 0), (0, 0, 255, 0))
        reference.save(source)
        result = subprocess.run(
            [sys.executable, "-B", PROJECT / "rpnimgstacker.py",
             "--extractcolorpallet", source],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        palette = source.with_name("reference.png.palette.json")
        profile = json.loads(palette.read_text(encoding="utf-8"))
        self.assertEqual(profile["colors"], [{"rgb": [255, 0, 0], "pixels": 11}])
        self.assertEqual(sum(profile["histograms"]["6"]["y"]), 11)

        self.make_input("gray.avif")
        self.run_stack(f'matchtocolorpalette("{palette}")', "write(png)")
        with Image.open(self.outputs / "gray.png") as output:
            red, green, blue = output.convert("RGB").getpixel((0, 0))
            self.assertGreater(red, 245)
            self.assertLess(max(green, blue), 10)

    def test_numbered_palette_matches_only_later_inputs(self):
        for name, value in (("a.avif", 30), ("b.avif", 100), ("c.avif", 225)):
            path = self.make_input(name, 4, 2)
            image = AvifImage.read(path)
            image.planes["y"] = array("B", [value]) * 8
            image.write(path)

        self.run_stack("matchtocolorpalette(2)", "write")
        result = {
            name: set(AvifImage.read(self.outputs / name).planes["y"])
            for name in ("a.avif", "b.avif", "c.avif")
        }
        self.assertEqual(result, {"a.avif": {30}, "b.avif": {100}, "c.avif": {100}})

        self.run_stack(options=("--extractcolorpallet", "b.avif"))
        palette = self.outputs / "b.avif.palette.json"
        self.assertEqual(
            json.loads(palette.read_text(encoding="utf-8"))["colors"],
            [{"rgb": [100, 100, 100], "pixels": 8}],
        )

    def test_fourier_view_plots_each_band_and_defaults_to_png(self):
        from math import sin, tau

        from PIL import Image

        width, height = 64, 12
        source = self.make_input("spectrum.avif", width, height)
        image = AvifImage.read(source)
        frequencies = (8, 16, 24)
        image.planes["y"] = array("B", (
            round(128 + 96 * sin(tau * frequency * x / width))
            for frequency in frequencies for _ in range(4) for x in range(width)
        ))
        image.write(source)

        self.run_stack(options=("--fourierview",))
        with Image.open(self.outputs / "spectrum.png") as output:
            self.assertEqual(output.size, (width + 400, 600))
            luma = output.convert("L")
            self.assertLess(luma.getpixel((10, 30)), 10)
            self.assertGreater(luma.getpixel((0, 0)), 115)
            for row, frequency in enumerate(frequencies):
                with self.subTest(row=row):
                    center_y = row * 200 + 100
                    delta = round(frequency * 136 / width)
                    # A sine wave peaks at both signs of its frequency.
                    self.assertGreater(luma.getpixel((width + 100 + delta, center_y - 18)), 230)
                    self.assertGreater(luma.getpixel((width + 300 + delta, center_y + 24)), 230)
                    self.assertGreater(luma.getpixel((width + 300 - delta, center_y - 24)), 230)
                    for center_x in (width + 100, width + 300):
                        for x, y in ((center_x - 68, center_y), (center_x + 68, center_y),
                                     (center_x, center_y - 47), (center_x, center_y + 47)):
                            self.assertGreaterEqual(luma.getpixel((x, y)), 180)
            for boundary in (4, 8):
                self.assertEqual(luma.crop((0, boundary, width, boundary + 1))
                                 .getextrema(), (240, 240))

    def test_fourier_view_preserves_taller_images_and_exports_avif(self):
        self.make_input("tall.avif", 9, 603)
        self.run_stack("write(avif)", options=("--fourierview",))
        self.assert_avif("output/tall.avif", (409, 603))

    def test_crosshair_draws_a_circle_and_two_full_length_axes(self):
        from PIL import Image

        self.make_input("crosshair.avif", 41, 25)
        self.run_stack("crosshair(2)", "write(png)")
        with Image.open(self.outputs / "crosshair.png") as output:
            luma = output.convert("L")
            self.assertEqual(luma.size, (41, 25))
            for point in ((0, 12), (40, 12), (20, 0), (20, 24), (19, 10), (21, 14)):
                self.assertGreater(luma.getpixel(point), 240, point)
            for point in ((0, 0), (19, 9), (21, 15), (0, 11), (19, 0)):
                self.assertLess(luma.getpixel(point), 180, point)

    def test_crosshair_scales_circle_and_axis_stroke_width(self):
        from PIL import Image

        self.make_input("crosshair.avif", 221, 221)
        self.run_stack("crosshair(100)", "write(png)")
        with Image.open(self.outputs / "crosshair.png") as output:
            luma = output.convert("L")
            self.assertEqual(sum(luma.getpixel((0, y)) > 240 for y in range(221)), 2)
            self.assertEqual(sum(luma.getpixel((x, 0)) > 240 for x in range(221)), 2)
            self.assertGreater(luma.getpixel((114, 10)), 240)
            self.assertGreater(luma.getpixel((114, 11)), 240)
            self.assertLess(luma.getpixel((114, 12)), 180)

    def test_axis_accepts_inline_or_stacked_labels_and_preserves_image(self):
        from PIL import Image

        self.make_input("axis.avif", 65, 41)
        self.run_stack('axis("Time, s","Height")', "write(png)")
        path = self.outputs / "axis.png"
        with Image.open(path) as output:
            inline = output.convert("L")
        self.run_stack('"Height"', '"Time, s"', "axis", "write(png)")
        with Image.open(path) as output:
            self.assertEqual(output.convert("L").tobytes(), inline.tobytes())

        left = inline.width - 65
        self.assertGreater(left, 0)
        self.assertGreater(inline.height, 41)
        self.assertGreater(inline.getpixel((left - 1, 0)), 240)
        self.assertGreater(inline.getpixel((inline.width - 1, 41)), 240)
        self.assertEqual(inline.crop((left, 0, inline.width, 41)).getextrema(),
                         (160, 160))
        self.assertGreater(inline.crop((0, 0, left - 1, 41)).getextrema()[1], 100)
        self.assertGreater(inline.crop((0, 42, inline.width, inline.height))
                           .getextrema()[1], 100)

        self.run_stack('axis("Time, s","Height")', "crop", "write(png)")
        with Image.open(path) as output:
            self.assertEqual(output.size, (65, 41))
            self.assertEqual(output.convert("L").getextrema(), (160, 160))

    def test_writecompressed_stores_only_top_y_svd_components(self):
        import numpy as np

        source = self.make_input("luma.avif", 4, 3)
        image = AvifImage.read(source)
        image.planes["y"] = array("B", [80, 0, 0, 0, 0, 40, 0, 0, 0, 0, 20, 0])
        image.write(source)
        self.make_input("second.avif", 4, 3)
        stdout = self.run_stack("select(uv)", "writecompressed(2)")

        self.assertEqual(stdout.splitlines(), [
            "Wrote luma.npz (rank 2).",
            "Wrote second.npz (rank 2).",
            "Wrote 2 files.",
        ])
        self.assertEqual(
            {path.name for path in self.outputs.iterdir()},
            {"luma.npz", "second.npz"},
        )
        with np.load(self.outputs / "luma.npz", allow_pickle=False) as archive:
            self.assertEqual(set(archive.files), {"U", "S", "Vt"})
            self.assertEqual(archive["U"].shape, (3, 2))
            self.assertEqual(archive["Vt"].shape, (2, 4))
            np.testing.assert_allclose(archive["S"], [80, 40])
            np.testing.assert_allclose(
                (archive["U"] * archive["S"]) @ archive["Vt"],
                [[80, 0, 0, 0], [0, 40, 0, 0], [0, 0, 0, 0]],
                atol=1e-10,
            )

    def test_write_avif_writes_each_input_to_the_output_directory(self):
        fixtures = (("first.avif", (16, 12)), ("second.AVIF", (20, 14)))
        for name, dimensions in fixtures:
            self.make_input(name, *dimensions)

        self.run_stack("write(avif)")

        for name, dimensions in fixtures:
            with self.subTest(image=name):
                destination = self.outputs / Path(name).with_suffix(".avif")
                self.assert_avif(
                    destination.relative_to(self.root), dimensions)
                self.assertEqual(
                    AvifImage.read(destination).planes,
                    AvifImage.read(self.inputs / name).planes,
                )

    def test_deferred_add_writes_once_using_last_filename(self):
        for filename, value in (("a.avif", 130), ("z.avif", 170)):
            path = self.make_input(filename, 4, 2)
            image = AvifImage.read(path)
            image.planes["y"] = array("B", [value]) * 8
            image.write(path)

        self.run_stack(
            "select(y)", "20", "inc", "[add:writelater]", "deselect",
            "{count}", "div", "write(avif)",
        )

        self.assertEqual(
            {path.name for path in self.outputs.iterdir()}, {"z.avif"}
        )
        result = AvifImage.read(self.outputs / "z.avif")
        self.assertEqual(set(result.planes["y"]), {170})
        self.assertEqual(set(result.planes["u"]), {128})
        self.assertEqual(set(result.planes["v"]), {128})

    def test_verbose_prints_resolved_stack_before_first_output(self):
        self.make_input("preview.avif", 4, 2)
        stdout = self.run_stack("writecompressed(1);invert", options=("--verbose",))
        lines = stdout.splitlines()
        self.assertEqual(lines[:-2], [
            "Stack (execution order)", "  invert", "  writecompressed(1)",
            "processing files ", "Wrote preview.npz (rank 1).", ".",
        ])
        self.assertRegex(lines[-2], r"^Processing time: [0-9]+\.[0-9]{2} s$")
        self.assertEqual(lines[-1], "Wrote 1 file.")

    def test_verbose_progress_wraps_at_sixty_and_ends_with_a_newline(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch

        from rpnimgstacker import Queue

        image = AvifImage(
            b"YUV4MPEG2 W1 H1 F25:1 Ip Cmono XCOLORRANGE=FULL", 8,
            {"y": array("B", [0])}, "1/13/1",
        )
        for count in (0, 60, 61):
            with self.subTest(count=count):
                sources = [self.inputs / f"{n}.avif" for n in range(count)]
                queue = Queue(sources, self.outputs, "avif", verbose=True)
                queue.setup(["invert"])
                stdout = StringIO()
                with (
                    patch.object(queue, "_read_image", return_value=image),
                    patch("rpnimgstacker.perf_counter", side_effect=(10, 11.25)),
                    redirect_stdout(stdout),
                ):
                    self.assertEqual(queue.loop(), 0)
                wrapped = "." * min(count, 60) + "\n"
                if count == 61:
                    wrapped += ".\n"
                self.assertEqual(stdout.getvalue(),
                                 "Stack (execution order)\n  invert\n"
                                 "processing files " + wrapped
                                 + "Processing time: 1.25 s\n")

    def test_invalid_stack_stops_before_decoding_or_making_output(self):
        (self.inputs / "invalid.avif").write_bytes(b"not an image")
        output = self.root / "unused"
        command = [
            sys.executable, "-B", PROJECT / "rpnimgstacker.py",
            "--input", self.inputs, "--output", output, "--verbose",
        ]
        for commands, error in (
            (("write", "typo", "invert"), "unknown command"),
            (("write", "label", "invert"), "label requires a string, number, or tuple"),
            (("write", "div", "0"), "division by zero"),
            (("write", "grid(0,2)"), "two positive integer spacings"),
            (("write", "typo", "[add:writelater]"), "unknown command"),
            (("write", "[add:writelater]", "[add:writelater]"), "can appear only once"),
            (("--dryrun", "write", "fontcolor(no-such-color)"), "unknown font color"),
        ):
            with self.subTest(commands=commands):
                result = subprocess.run(
                    [*command, *commands], capture_output=True, text=True,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("invalid stack", result.stderr)
                self.assertIn(error, result.stderr)
                self.assertNotIn("processing files", result.stdout)
                self.assertFalse(output.exists())

    def test_dry_run_skips_decoding_and_output_creation(self):
        (self.inputs / "invalid.avif").write_bytes(b"not an image")
        (self.inputs / "ignored.txt").touch()
        destination = self.root / "unused"
        result = subprocess.run(
            [sys.executable, "-B", PROJECT / "rpnimgstacker.py",
             "--input", self.inputs, "--output", destination, "--dryrun",
             "--verbose", "--fourierview", "invert"],
            check=True, capture_output=True, text=True,
        )
        self.assertEqual(result.stdout.splitlines(), [
            "Stack (execution order)", "  invert", "  write(png)",
            "Dry run. Matched 1 input file.",
        ])
        self.assertEqual(result.stderr, "")
        self.assertFalse(destination.exists())

        result = subprocess.run(
            [sys.executable, "-B", PROJECT / "rpnimgstacker.py",
             "--extractcolorpallet", self.inputs / "invalid.avif",
             "--output", destination, "--dry-run"],
            check=True, capture_output=True, text=True,
        )
        self.assertIn("Dry run. Would save the palette", result.stdout)
        self.assertFalse(destination.exists())

    def test_semicolons_separate_stack_commands_in_one_argument(self):
        path = self.make_input("grouped.avif", 4, 2)
        self.run_stack("write; invert")
        output = self.outputs / path.name
        self.assertEqual(set(AvifImage.read(output).planes["y"]), {95})

        self.run_stack("write(avif);invert", options=("--fourierview",))
        self.assert_avif("output/grouped.avif", (404, 600))

    def test_stack_separator_preserves_nested_semicolons_and_text(self):
        from rpnimgstacker import split_stack_argument

        commands = [
            "write",
            "turtle(forward(10);right(90))",
            "matrix(1,2;3,4)",
            "label(Don't; split this)",
            'f"{});{:.2f}"',
            "f'first;second'",
            '"quoted; text"',
            "{first;second}",
        ]
        self.assertEqual(split_stack_argument(" ; ".join(commands)), commands)

    def test_grid_draws_repeated_lines_with_default_y_and_stack_color(self):
        source = self.make_input("grid.avif", 8, 7)
        output = self.outputs / source.name
        self.run_stack("grid(3,2)", "write")
        image = AvifImage.read(output)
        expected = [
            222 if (x and x % 3 == 0) or (y and y % 2 == 0) else 160
            for y in range(7) for x in range(8)
        ]
        self.assertEqual(list(image.planes["y"]), expected)
        self.assertEqual(set(image.planes["u"]), {128})
        self.assertEqual(set(image.planes["v"]), {128})

        self.run_stack('"black"', "grid(3,2)", "write")
        image = AvifImage.read(output)
        self.assertEqual(list(image.planes["y"]),
                         [0 if value == 222 else 160 for value in expected])

    def test_grid_rejects_old_three_argument_form(self):
        from operations import IMOPSTACK

        image = AvifImage.read(self.make_input("grid.avif"))
        with self.assertRaisesRegex(ValueError, "two positive integer spacings"):
            IMOPSTACK(("grid(1,1,222)",)).process(image, self.outputs / "grid.avif")

    def test_invert_exports_a_negative_and_respects_channel_selection(self):
        path = self.make_input("invert.avif", 4, 2)
        source = AvifImage.read(path)
        source.planes["u"] = array("B", [100]) * 8
        source.write(path)

        self.run_stack("invert", "write")
        output = self.outputs / path.name
        self.assertEqual(
            {channel: set(samples)
             for channel, samples in AvifImage.read(output).planes.items()},
            {"y": {95}, "u": {156}, "v": {128}},
        )
        self.run_stack("select(y)", "invert", "write")
        self.assertEqual(
            {channel: set(samples)
             for channel, samples in AvifImage.read(output).planes.items()},
            {"y": {95}, "u": {100}, "v": {128}},
        )

    def test_invert_uses_limited_range_and_image_bit_depth(self):
        from operations import IMOPSTACK

        image = AvifImage(
            b"YUV4MPEG2 W2 H1 F25:1 Ip C444p10 XCOLORRANGE=LIMITED",
            10,
            {"y": array("H", [64, 940]), "u": array("H", [64, 960]),
             "v": array("H", [512, 512])},
            "1/13/1",
        )
        IMOPSTACK(("invert",)).process(image, self.outputs / "unused.avif")
        self.assertEqual(image.planes, {
            "y": array("d", [940, 64]), "u": array("d", [960, 64]),
            "v": array("d", [512, 512]),
        })

    def test_mul_zero_changes_only_selected_uv_channels(self):
        self.make_input("color.avif")
        original = AvifImage.read(self.inputs / "color.avif")

        self.run_stack("select(uv)", "0", "mul", "write(avif)")

        output = AvifImage.read(self.outputs / "color.avif")
        self.assertEqual(output.planes["y"], original.planes["y"])
        for channel in ("u", "v"):
            with self.subTest(channel=channel):
                self.assertTrue(any(original.planes[channel]))
                self.assertEqual(len(output.planes[channel]), len(
                    original.planes[channel]))
                self.assertEqual(set(output.planes[channel]), {0})

    def test_apply_operations_from_top_to_bottom(self):
        self.make_input("landscape.avif", 120, 80)
        self.run_stack("rotate(90)", "crop(0,0,80,120)", "write(avif)")
        self.assert_avif("output/landscape.avif", (80, 120))

        # This sample extends below the original image and exists after
        # rotation.
        y = AvifImage.read(self.outputs / "landscape.avif").planes["y"]
        self.assertEqual(y[95 * 80 + 40], 160)
        self.assertEqual(y[95 * 80], 0)

    def test_apply_the_same_stack_to_every_image(self):
        self.make_input("first.avif", 120, 80)
        self.make_input("second.AVIF", 90, 60)
        self.run_stack("rotate(90)", "write(avif)")
        for name, dimensions in (
            ("first", (180, 180)),
            ("second", (136, 136)),
        ):
            with self.subTest(image=name):
                self.assert_avif(f"output/{name}.avif", dimensions)

    def test_name_the_output_using_the_input_filename(self):
        examples = (
            ("photos/portrait.AVIF", "portrait.avif"),
            ("scans/cover.final.avif", "cover.final.avif"),
            ("holidays/holiday photo.avif", "holiday photo.avif"),
        )
        for source, destination in examples:
            with self.subTest(source=source):
                image = self.make_input(source)
                self.run_stack("write(avif)", input_dir=image.parent)
                self.assert_avif(Path("output") / destination)
        self.assertEqual(
            {path.name for path in self.outputs.iterdir()},
            {destination for _, destination in examples},
        )


if __name__ == "__main__":
    unittest.main()
