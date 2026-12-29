#!/usr/bin/env python3
"""
Module: check_admin_sections

Fails when a settings screen draws its parts outside the shared arrangement (docs/ux-style-guide.md, "Pattern: navigation
controls", "Pattern: headed settings group" and "Pattern: filter panel placement").

Checks `frontend/src/**/*.tsx|ts` (stories and tests excluded), each rule with a marker that states the reason on the line
or the line above it:
- A section reached from a settings menu has a heading: no bare `card` in a module's registration (`modules/*/module.ts`) or
  in an organisation or project panel (`Org*.tsx`, `Project*.tsx` ending in `Panel` or `Section`), unless the card opens
  with its own heading. Use `CollapsibleSection`,
  or `RecordSectionCard` where the section also shows an opened record. Marker: `card-heading-ok: <reason>`.
- A table's controls are in its heading row: no right-aligned `row` in a settings panel or a Governance screen. Use
  `HeadingToolbar`. Marker: `toolbar-row-ok: <reason>`.
- A list that can grow has a search: each `<DirectoryTable` and `<RecordList` stands inside `FilteredRows`, `FilteredList` or
  `ListPageLayout`, or in a file that draws its own `FilterPanel` (a panel of the Resources page, a list view shared by several
  pages). In `modules/traceability` the `FilterPanel` alone is not enough. Marker: `filter-not-needed: <reason>`.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"

PANEL = re.compile(r"(?:^|/)(?:Org|Project)\w*(?:Panel|Section)\.tsx$")
BARE_CARD = re.compile(r"className(?:=|:\s*)\"card(?: [\w-]+)*\"")
HEADING = re.compile(r"<h[1-6]\b")
TOOLBAR_ROW = re.compile(r"className=\"row\"[^>]*justifyContent: \"flex-end\"")
TOOLBAR_FILE = re.compile(r"(?:Panel|Tab|Section|Table)\.tsx$")
TABLE = re.compile(r"<(?:DirectoryTable|RecordList)\b")
# The shared list itself, whose callers are the ones checked.
LIST_COMPONENTS = {"components/RecordList.tsx"}
FILTERED = ("FilteredRows", "FilteredList", "ListPageLayout")
RULES = {
    "card-heading-ok": "a settings section needs a heading: use CollapsibleSection or RecordSectionCard",
    "toolbar-row-ok": "a table's controls belong in its heading row: use HeadingToolbar",
    "filter-not-needed": "a list that can grow has a search: use FilteredRows",
}


def _excused(lines: list[str], index: int, marker: str) -> bool:
    """
    Tells whether a line carries a rule's marker with a reason.

    Args:
        lines: The lines of the file.
        index: The line in question, from 0.
        marker: The rule's marker.

    Returns:
        True when the marker and a reason are on the line or the line above it.
    """
    return any(re.search(rf"{marker}:\s*\S", line) for line in lines[max(index - 1, 0):index + 1])


def _inside_filter(lines: list[str], index: int) -> bool:
    """
    Tells whether a table stands inside one of the shared filtered arrangements.

    Args:
        lines: The lines of the file.
        index: The line of the table's opening tag, from 0.

    Returns:
        True when an arrangement opened above the table is not closed before it.
    """
    above = "\n".join(lines[:index])
    return any(len(re.findall(rf"<{name}\b", above)) > above.count(f"</{name}>") for name in FILTERED)


def file_violations(relative: str, source: str) -> list[tuple[int, str]]:
    """
    Finds the lines of one file that break a rule.

    Args:
        relative: The path below `frontend/src`, which decides the rules that apply.
        source: The text of the file.

    Returns:
        `(line number, marker of the rule)` for each offence, in line order.
    """
    lines = source.splitlines()
    governance = relative.startswith("modules/traceability/")
    registration = bool(re.fullmatch(r"modules/\w+/module\.tsx?", relative))
    lists = relative not in LIST_COMPONENTS and (governance or "<FilterPanel" not in source)
    found = []
    for index, line in enumerate(lines):
        if line.lstrip().startswith(("//", "*", "/*")):
            continue
        broken = []
        if (registration or PANEL.search(relative)) and BARE_CARD.search(line) and not HEADING.search("\n".join(lines[index:index + 2])):
            broken.append("card-heading-ok")
        if TOOLBAR_FILE.search(relative) and TOOLBAR_ROW.search(line):
            broken.append("toolbar-row-ok")
        if lists and TABLE.search(line) and not _inside_filter(lines, index):
            broken.append("filter-not-needed")
        found += [(index + 1, marker) for marker in broken if not _excused(lines, index, marker)]
    return found


def violations() -> list[str]:
    """Returns `path:line: message` for every offence in the frontend source."""
    found = []
    for path in sorted([*SRC.rglob("*.tsx"), *SRC.glob("modules/*/module.ts")]):
        if path.name.endswith((".stories.tsx", ".test.tsx")):
            continue
        relative = path.relative_to(SRC).as_posix()
        for number, marker in file_violations(relative, path.read_text(encoding="utf-8")):
            found.append(f"{relative}:{number}: {RULES[marker]}, or state `{marker}: <reason>`.")
    return found


def main() -> int:
    """Prints each offending line and exits 1 when there is any."""
    found = violations()
    for item in found:
        print(item)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
