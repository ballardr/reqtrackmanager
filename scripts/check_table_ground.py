#!/usr/bin/env python3
"""
Module: check_table_ground

Fails when a stylesheet rule paints the card surface (white in the light theme) on a table, a row or a cell, which shows a
white column, header or row when the table is placed on the page instead of a card (docs/ux-style-guide.md, "Pattern: table
ground"). The baseline is empty.

Rule checked in `frontend/src/**/*.css`: a rule whose selector reaches a table part (`table`, `thead`, `tbody`, `tfoot`, `tr`,
`th`, `td`, a class ending in `-table`, the folder tree's header, row and cell, a `role` of row, cell or column header) must
not set `background`, `background-color` or a `--*-bg` variable to `var(--color-surface)`, `#fff`, `#ffffff` or `white`. An opaque fill (a sticky
column that hides what scrolls under it) takes `var(--ground)`, the colour directly behind the table; a tint is a mix of a
text or primary colour into `var(--ground)`.

A rule is exempt when its body carries a `table-ground-ok: <reason>` comment. The browser-side twin is
`frontend/src/testing/tableGround.ts`, which runs after every Storybook story.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"

CSS_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
TABLE_PART = re.compile(
    r"(?<![\w.#-])(?:table|thead|tbody|tfoot|tr|th|td)(?![\w-])"
    r"|\.[\w-]*-table(?![\w])|\.directory-table[\w-]*|\.folder-tree-(?:header|row|name-cell|band)"
    r"|\[role=[\"']?(?:row|cell|gridcell|columnheader|rowheader|rowgroup)[\"']?\]"
)
SURFACE_FILL = re.compile(
    r"(?:^|;)\s*(?:background(?:-color)?|--[\w-]*bg)\s*:\s*(?:var\(--color-surface\)|#fff(?:fff)?|white)\s*(?:!important)?\s*(?=;|$)", re.M
)


def _violations_in(path: Path) -> list[str]:
    """Returns the rules of one stylesheet that paint the card surface on a table part."""
    found = []
    text = path.read_text(encoding="utf-8")
    for rule in CSS_RULE.finditer(text):
        body = rule.group(2)
        if "table-ground-ok:" in body:
            continue
        selectors = [part.strip() for part in re.sub(r"/\*.*?\*/", "", rule.group(1), flags=re.S).split(",")]
        reached = [s for s in selectors if TABLE_PART.search(s)]
        if not reached or not SURFACE_FILL.search(re.sub(r"/\*.*?\*/", "", body, flags=re.S)):
            continue
        line = text.count("\n", 0, rule.start(2)) + 1
        found.append(
            f"{path.relative_to(SRC).as_posix()}:{line}: `{reached[0][:60]}` paints the card surface; use `var(--ground)` "
            "(or a tint of it) so the table shows no white off a card."
        )
    return found


def violations() -> list[str]:
    """Returns `path:line: message` for every table rule that paints the card surface."""
    found = []
    for path in sorted(SRC.rglob("*.css")):
        found.extend(_violations_in(path))
    return found


def main() -> int:
    """Prints each offending rule and exits 1 when there is any."""
    found = violations()
    for item in found:
        print(item)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
