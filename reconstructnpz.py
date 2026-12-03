# Copyright © 2026 Aha80
# SPDX-License-Identifier: Python-2.0.1
#
# This file is part of rpnimgstacker. See COPYING for the license terms.

"""Reconstruct grayscale PNGs from compressed images in output/."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory

__version__ = ("0.0.3", "2026-12-03")


def main() -> int:
    import numpy as np
    from PIL import Image

    failed = False
    for source in sorted(Path("output").glob("*.npz")):
        destination = source.with_suffix(".png")
        try:
            with np.load(source, allow_pickle=False) as archive:
                luma = (archive["U"] * archive["S"]) @ archive["Vt"]
            pixels = np.clip(np.rint(luma), 0, 255).astype(np.uint8)
            with TemporaryDirectory(dir=destination.parent) as folder:
                temporary = Path(folder) / destination.name
                Image.fromarray(pixels).save(temporary)
                temporary.replace(destination)
        except (OSError, ValueError, KeyError) as exc:
            print(f"reconstructnpz: {source}: {exc}", file=sys.stderr)
            failed = True
        else:
            print(f"Saved: {destination}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
