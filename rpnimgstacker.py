#!/usr/bin/env python3
# Copyright © 2026 Aha80
# SPDX-License-Identifier: Python-2.0.1
#
# This file is part of rpnimgstacker. See COPYING for the license terms.

"""Process AVIF, JPEG, and PNG images in batches with an operation stack."""

import argparse
from dataclasses import dataclass
from inspect import getdoc
from itertools import batched
from pathlib import Path
import sys
from time import perf_counter

from avif_image import AvifImage
from color_palette import save_palette
from operations import ADD_WRITE_LATER, BatchSum, IMOPSTACK
from operations import channel_statistics, ifontcolor

__version__ = ("0.1.0", "2026-12-04")

PROGRAM_NAME = "rpnimgstacker"
PROJECT_URL = "https://github.com/zialo1/imgrpnstacker"
BUG_REPORT_URL = f"{PROJECT_URL}/issues"


def report_error(source: Path, error: Exception) -> None:
    print(f"{PROGRAM_NAME}: {source}: {error}", file=sys.stderr)


def split_stack_argument(argument: str) -> list[str]:
    """Split only on semicolons outside argument lists and quoted values."""
    if ";" not in argument:
        return [argument]

    commands = []
    closing_delimiters = []
    matching = {"(": ")", "{": "}"}
    quote = ""
    previous = ""
    start = index = 0
    while index < len(argument):
        character = argument[index]
        if quote:
            if character == "\\":
                index += 2
                continue
            if argument.startswith(quote, index):
                index += len(quote)
                previous = character
                quote = ""
                continue
        elif character in {"'", '"'} and (
            not previous or previous in {"(", "{", ",", "=", "'", '"'}
            or (not closing_delimiters and argument[start:index].strip() == "f")
        ):
            triple = character * 3
            quote = triple if argument.startswith(triple, index) else character
            index += len(quote)
            continue
        elif character in matching:
            closing_delimiters.append(matching[character])
        elif closing_delimiters and character == closing_delimiters[-1]:
            closing_delimiters.pop()
        elif character == ";" and not closing_delimiters:
            commands.append(argument[start:index].strip())
            start = index + 1
            previous = ""
            index += 1
            continue

        if not quote and not character.isspace():
            previous = character
        index += 1

    if not commands:
        return [argument]
    commands.append(argument[start:].strip())
    return [command for command in commands if command]


INPUT_READERS = {
    "avif": AvifImage.read,
    "jpeg": AvifImage.read_jpeg,
    "jpg": AvifImage.read_jpeg,
    "png": AvifImage.read_png,
}


class FileProgress:
    def __init__(self) -> None:
        self.dots_on_line = 0
        self.line_open = True
        print("processing files ", end="", flush=True)
        self.started_at = perf_counter()

    def advance(self) -> None:
        print(".", end="", flush=True)
        self.line_open = True
        self.dots_on_line += 1
        if self.dots_on_line == 60:
            self.finish_line()

    def finish_line(self) -> None:
        if self.line_open:
            print(flush=True)
            self.line_open = False
            self.dots_on_line = 0

    def report(self, message: str) -> None:
        self.finish_line()
        print(message, flush=True)

    def finish(self) -> None:
        elapsed = perf_counter() - self.started_at
        self.report(f"Processing time: {elapsed:.2f} s")


class Queue:
    """Load and process matching files one image at a time."""

    def __init__(
        self, sources: list[Path], output_dir: Path, input_type: str, *,
        fourier_view: bool = False, verbose: bool = False, dry_run: bool = False,
    ) -> None:
        self.output_dir = output_dir
        self.fourier_view = fourier_view
        self.verbose = verbose
        self.dry_run = dry_run
        self._progress: FileProgress | None = None
        self._read_image = INPUT_READERS[input_type]
        self.stack: list[str] = []
        self.current: tuple[Path, int, AvifImage,
                            dict[str, dict[str, float]]] | None = None
        self.files_written = 0
        self.failed = False
        self.image_count = len(sources)
        self._sources = enumerate(sources, 1)

    def setup(self, commands: list[str]) -> None:
        """Set the operation stack with its bottom command first."""
        self.stack = list(commands)

    def load(self) -> bool:
        """Load the next readable image and compute its channel statistics."""
        self.current = None
        for number, source in self._sources:
            try:
                image = self._read_image(source)
            except (OSError, ValueError) as exc:
                self._report_error(source, exc)
                continue
            self.current = source, number, image, channel_statistics(image)
            return True
        return False

    def loop(self) -> int:
        if self.verbose:
            lines = ["Stack (execution order)"]
            lines.extend(f"  {operation}" for operation in reversed(self.stack))
            print("\n".join(lines), flush=True)
        if self.dry_run:
            return 0

        progress = FileProgress() if self.verbose else None
        self._progress = progress
        operations = IMOPSTACK(
            tuple(self.stack), fourier_view=self.fourier_view,
            report_write=progress.report if progress is not None else None,
        )
        reduction = BatchSum() if ADD_WRITE_LATER in self.stack else None
        last_source = None
        if self.current is None:
            self.load()
        while self.current is not None:
            source, number, image, statistics = self.current
            try:
                if operations.process(
                    image, self.output_dir / source.name, statistics,
                    image_count=self.image_count, image_number=number,
                    batch_sum=reduction,
                ):
                    self.files_written += 1
                last_source = source
                if progress is not None:
                    progress.advance()
            except (OSError, ValueError) as exc:
                self._report_error(source, exc)
            self.load()
        if reduction is not None and last_source is not None:
            try:
                if reduction.finish():
                    self.files_written += 1
            except (OSError, ValueError) as exc:
                self._report_error(last_source, exc)
        if progress is not None:
            progress.finish()
        self._progress = None
        return self.files_written

    def _report_error(self, source: Path, error: Exception) -> None:
        if self._progress is not None:
            self._progress.finish_line()
        report_error(source, error)
        self.failed = True


class StackHelpAction(argparse.Action):
    """Print the stack reference before validating required arguments."""

    def __call__(self, parser, namespace, values, option_string=None):
        print(getdoc(IMOPSTACK))
        print("\nNamed colors for fontcolor(color)")
        other_colors = [
            name for name in ifontcolor.names() if name not in ifontcolor.miller_hues
        ]
        print("  " + ", ".join(other_colors))
        print(
            "  Additional hues based on the color system of Edith Jeanblanc "
            "Miller (1902–1972), with RGB values in parentheses."
        )
        hues = (
            f"{name} ({red},{green},{blue})"
            for name, (red, green, blue) in ifontcolor.miller_hues.items()
        )
        for group in batched(hues, 3):
            print("  millerhue: " + ", ".join(group))
        parser.exit()


@dataclass(frozen=True)
class PaletteExtraction:
    source: Path
    destination: Path
    dry_run: bool = False

    def run(self) -> int:
        if self.dry_run:
            print(f"Dry run. Would save the palette from {self.source} "
                  f"to {self.destination}.")
            return 0
        try:
            save_palette(self.source, self.destination)
        except (OSError, ValueError) as exc:
            report_error(self.source, exc)
            return 1
        print(f"Wrote {self.destination}.")
        return 0


class CLIHandler:
    """Create a processing queue from the command line."""

    @staticmethod
    def parse_args(argv: list[str] | None = None) -> Queue | PaletteExtraction:
        parser = argparse.ArgumentParser(
            prog=PROGRAM_NAME,
            description=__doc__,
            epilog=(
                "Use --help-with-stack for the operation reference.\n"
                f"Report bugs at {BUG_REPORT_URL}\n"
                f"Project home page: {PROJECT_URL}"
            ),
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        release, released_on = __version__
        parser.add_argument(
            "--version",
            action="version",
            version=(
                f"{PROGRAM_NAME} {release}\n"
                "Copyright (C) 2026 Aha80\n"
                "License: Python-2.0.1 "
                "<https://spdx.org/licenses/Python-2.0.1.html>\n"
                "You are free to change and redistribute this software.\n"
                "There is no warranty, to the extent permitted by law.\n"
                f"Released {released_on}\n\n"
                "Codec license references\n"
                "  AVIF (libavif) "
                "<https://github.com/AOMediaCodec/libavif/blob/main/LICENSE>\n"
                "  PNG (libpng) "
                "<https://github.com/pnggroup/libpng/blob/libpng18/LICENSE.md>\n"
                "  JPEG (libjpeg-turbo) "
                "<https://github.com/libjpeg-turbo/libjpeg-turbo/blob/main/LICENSE.md>"
            ),
        )
        parser.add_argument(
            "--help-with-stack",
            action=StackHelpAction,
            nargs=0,
            help="Show stack syntax and available image operations and exit",
        )
        inputs = parser.add_mutually_exclusive_group()
        inputs.add_argument("--input", type=Path, help="Input directory")
        inputs.add_argument("--inputfile", type=Path,
                            help="Process one AVIF, JPEG, or PNG image")
        parser.add_argument("--output",
                            type=Path, help="Output directory")
        parser.add_argument(
            "--inputtype",
            type=lambda value: value.lower().removeprefix("."),
            choices=sorted(INPUT_READERS),
            help=(
                "Input type (directory default: avif). "
                "For --inputfile, defaults to the file extension."
            ),
        )
        parser.add_argument(
            "--verbose", action="store_true",
            help="Print the stack in execution order and show file progress",
        )
        parser.add_argument(
            "--dryrun", "--dry-run", dest="dry_run", action="store_true",
            help="Preview the run without processing images or writing output",
        )
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument(
            "--extractcolorpallet", "--extractcolorpalette",
            type=Path, metavar="FILENAME",
            help="Save a reference image's colors and histograms as JSON",
        )
        mode.add_argument(
            "--fourierview",
            action="store_true",
            help="Append Fourier magnitude and phase plots (default PNG)",
        )
        parser.add_argument(
            "commands",
            nargs="*",
            help=(
                "Operation stack from bottom to top (last argument runs first)"
            ),
        )
        args = parser.parse_args(argv)
        args.commands = [
            command for argument in args.commands
            for command in split_stack_argument(argument)
        ]

        if args.extractcolorpallet is not None:
            if args.inputfile is not None:
                parser.error("--extractcolorpallet takes its own input filename")
            if args.commands:
                parser.error(
                    "--extractcolorpallet does not take stack commands"
                )
            source = args.extractcolorpallet
            if args.input is not None and not source.is_absolute():
                source = args.input / source
            output_dir = args.output or source.parent
            return PaletteExtraction(
                source, output_dir / f"{source.name}.palette.json",
                dry_run=args.dry_run,
            )
        if args.input is None and args.inputfile is None:
            parser.error("specify an input with --input or --inputfile")
        if args.output is None:
            parser.error("--output is required")

        if args.fourierview:
            if any(
                token.startswith("writecompressed(") for token in args.commands
            ):
                parser.error(
                    "--fourierview requires image output, such as write(png)"
                )
            if not any(
                token == "write" or token.startswith("write(")
                for token in args.commands
            ):
                args.commands.insert(0, "write(png)")
        elif not args.commands and not args.dry_run:
            parser.error("at least one stack command is required")

        if args.inputfile is not None:
            source = args.inputfile
            if not source.is_file():
                parser.error(f"input file does not exist or is not a file: {source}")
            suffix = source.suffix.lower().removeprefix(".")
            if suffix not in INPUT_READERS:
                parser.error(
                    f"input file must have an AVIF, JPEG, or PNG extension: {source}"
                )
            input_type = args.inputtype or suffix
            if input_type.replace("jpg", "jpeg") != suffix.replace("jpg", "jpeg"):
                parser.error(f"--inputtype does not match the extension of {source}")
            sources = [source]
        else:
            if not args.input.is_dir():
                parser.error(
                    "input directory does not exist or is not a directory: "
                    f"{args.input}"
                )
            input_type = args.inputtype or "avif"
            extensions = (
                {".jpg", ".jpeg"} if input_type in {"jpg", "jpeg"}
                else {f".{input_type}"}
            )
            try:
                sources = [
                    path for path in sorted(args.input.iterdir())
                    if path.is_file() and path.suffix.lower() in extensions
                ]
            except OSError as exc:
                parser.error(
                    f"cannot list input directory {args.input}: {exc.strerror}"
                )

        try:
            IMOPSTACK(tuple(args.commands)).validate(len(sources))
        except (OSError, ValueError) as exc:
            parser.error(f"invalid stack: {exc}")

        if not args.dry_run:
            try:
                args.output.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                parser.error(
                    f"cannot create output directory {args.output}: {exc.strerror}"
                )

        queue = Queue(
            sources, args.output, input_type,
            fourier_view=args.fourierview, verbose=args.verbose,
            dry_run=args.dry_run,
        )
        queue.setup(args.commands)
        return queue


def main(argv: list[str] | None = None) -> int:
    command = CLIHandler.parse_args(argv)
    if isinstance(command, PaletteExtraction):
        return command.run()
    written = command.loop()
    if command.dry_run:
        noun = "file" if command.image_count == 1 else "files"
        print(f"Dry run. Matched {command.image_count} input {noun}.")
        return 0
    noun = "file" if written == 1 else "files"
    print(f"Wrote {written} {noun}.")
    return int(command.failed)


if __name__ == "__main__":
    raise SystemExit(main())
