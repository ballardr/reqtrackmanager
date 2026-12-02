#!/usr/bin/env python3
"""
Module: compare

Compares freshly taken documentation screenshots with the committed ones, so a run that captured the wrong page or state
is found without opening every image: the mean absolute pixel difference of each pair, largest first, and a contact sheet
of the pairs that differ most (old on the left, new on the right).

Usage: python3 compare.py <new-dir> [<old-dir>] [--sheet <path>] [--top N]
The old folder defaults to the docs website's screenshot folder. Requires Pillow and numpy.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

DOCS = Path(__file__).resolve().parents[3] / "docs" / "website" / "static" / "img" / "screenshots"


def difference(old: Path, new: Path) -> float:
    """Returns the mean absolute grey difference (0 to 255) of two images over their common top-left area."""
    a = np.asarray(Image.open(old).convert("L"), dtype=np.int16)
    b = np.asarray(Image.open(new).convert("L"), dtype=np.int16)
    h, w = min(a.shape[0], b.shape[0]), min(a.shape[1], b.shape[1])
    size_penalty = 40.0 if a.shape != b.shape else 0.0
    return float(np.abs(a[:h, :w] - b[:h, :w]).mean()) + size_penalty


def main(argv: list[str]) -> int:
    """Prints the differences and writes the contact sheet; returns 0."""
    parser = argparse.ArgumentParser(description="Compare new documentation screenshots with the committed ones.")
    parser.add_argument("new_dir", type=Path)
    parser.add_argument("old_dir", type=Path, nargs="?", default=DOCS)
    parser.add_argument("--sheet", type=Path, help="write a contact sheet of the largest differences here")
    parser.add_argument("--top", type=int, default=8, help="pairs on the contact sheet")
    args = parser.parse_args(argv)
    rows = sorted(
        ((difference(args.old_dir / p.name, p), p.name) for p in args.new_dir.glob("*.png") if (args.old_dir / p.name).exists()),
        reverse=True,
    )
    for score, name in rows:
        print(f"{score:7.2f}  {name}")
    if args.sheet and rows:
        w, h = 640, 400
        picked = rows[: args.top]
        canvas = Image.new("RGB", (w * 2, h * len(picked)), "white")
        for i, (_, name) in enumerate(picked):
            for j, folder in enumerate((args.old_dir, args.new_dir)):
                im = Image.open(folder / name).convert("RGB").resize((w, h))
                ImageDraw.Draw(im).text((4, 2), f"{'old' if j == 0 else 'new'} {name}", fill="red")
                canvas.paste(im, (j * w, i * h))
        canvas.save(args.sheet)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
