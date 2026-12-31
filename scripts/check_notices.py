#!/usr/bin/env python3
"""
Module: check_notices

Fails when a component draws a standing notice of its own instead of the shared `Notice` (docs/ux-style-guide.md, "Pattern:
standing notice"). The baseline is empty.

Rules checked in `frontend/src/**/*.tsx`, stories excepted:
- a `color` or `borderColor`-style property set to `var(--color-warning)`: a coloured line is not a notice;
- one element that is both a `card` and `role="note"`: a hand-drawn notice box;
- an `InlineMessage` with `tone="warning"`: that component reports the result of an action.

A drawing that uses the colour as data carries `notice-ok: <reason>` on the line or the line above.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"

COLOURED = re.compile(r"\b(?:color|border\w*)\s*:\s*[\"'`][^\"'`\n]*var\(--color-warning\)")
TAG = re.compile(r"<(?:div|section|aside|p|InlineMessage)\b(?:=>|[^>])*>", re.S)
CARD = re.compile(r"className=\{?[\"'`][^\"'`]*\bcard\b")


def _violations_in(path: Path) -> list[str]:
    """Returns the hand-drawn notices of one component file."""
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    found: list[tuple[int, str]] = []
    for match in COLOURED.finditer(text):
        found.append((match.start(), "colours text or an edge as a warning"))
    for match in TAG.finditer(text):
        tag = match.group(0)
        if tag.startswith("<InlineMessage"):
            if re.search(r"tone=\{?[\"']warning[\"']", tag):
                found.append((match.start(), "gives an InlineMessage a warning tone"))
        elif CARD.search(tag) and re.search(r"role=[\"']note[\"']", tag):
            found.append((match.start(), "draws a card as a note"))
    reported = []
    for start, what in sorted(found):
        line = text.count("\n", 0, start) + 1
        if any("notice-ok:" in near for near in lines[max(0, line - 2):line]):
            continue
        reported.append(f"{path.relative_to(SRC).as_posix()}:{line}: {what}; use `Notice` (components/Notice.tsx).")
    return reported


def violations() -> list[str]:
    """Returns `path:line: message` for every hand-drawn standing notice."""
    found = []
    for path in sorted(SRC.rglob("*.tsx")):
        if not path.name.endswith(".stories.tsx"):
            found.extend(_violations_in(path))
    return found


def main() -> int:
    """Prints each offending element and exits 1 when there is any."""
    found = violations()
    for item in found:
        print(item)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
