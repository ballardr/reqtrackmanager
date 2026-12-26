#!/usr/bin/env python3
"""
Module: check_policy_tables

Fails when a per-type policy table would list every registered record type. A `PolicyTable` shows its general row and
only the types that have a rule of their own, which the caller states with `given` (docs/ux-style-guide.md, "Pattern:
policy table"). A table whose rows are already limited that way says so beside it.

Checks `frontend/src/**/*.tsx` (stories and tests excluded): every `<PolicyTable` element carries `given=`, or the line
above it holds `policy-table-exempt: <reason>`; and every screen that draws `<AddRecordType` also uses `useAddedTypes`, so
a type added with no rule yet is marked "Not saved" and can be discarded like on every other such screen, or states the
same marker with its reason. A table by kind of policy (`KIND_TABLES`) keeps its general row and its Add button.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"

OPENING = re.compile(r"<PolicyTable\b")
EXEMPT = re.compile(r"policy-table-exempt:\s*\S")
# Tables with one row per kind of policy: what each must hold to show the general row and to add a kind on purpose.
KIND_TABLES = {"modules/traceability/DefinitionKindTable.tsx": ("kind: ALL_KINDS", ".filter((setting) => setting.own)", "<AddRecordType")}
# The element ends at the first line that closes it; its attributes hold nested braces and arrows.
CLOSING = re.compile(r"^\s*/>|/>\s*$")


def element_violations(source: str) -> list[int]:
    """
    Finds the policy tables that neither filter their rows nor state why.

    Args:
        source: The text of one TSX file.

    Returns:
        The line number of each offending `<PolicyTable`.
    """
    lines = source.splitlines()
    found = []
    for index, line in enumerate(lines):
        opening = OPENING.search(line)
        if not opening or line.lstrip().startswith(("//", "*", "/*")):
            continue
        if index and EXEMPT.search(lines[index - 1]):
            continue
        element = [line[opening.start():]]
        for following in lines[index + 1:]:
            if CLOSING.search(element[-1]):
                break
            element.append(following)
        if not re.search(r"\sgiven=", "\n".join(element)):
            found.append(index + 1)
    return found


def add_type_violations(source: str) -> list[int]:
    """
    Finds a screen that offers "Add record type" without the shared added-types behaviour.

    Args:
        source: The text of one TSX file.

    Returns:
        The line number of each `<AddRecordType`, with no stated reason above it, in a file that does not use `useAddedTypes`.
    """
    if "useAddedTypes(" in source:
        return []
    lines = source.splitlines()
    return [
        index + 1 for index, line in enumerate(lines)
        if re.search(r"<AddRecordType\b", line) and not line.lstrip().startswith(("//", "*", "/*"))
        and not (index and EXEMPT.search(lines[index - 1]))
    ]


def kind_table_violations(relative: str, source: str) -> list[str]:
    """
    Finds what a table by kind of policy lacks: its general row, its rows limited to the kinds set on purpose, or Add.

    Args:
        relative: The path below `frontend/src`.
        source: The text of the file.

    Returns:
        Each part of `KIND_TABLES` the file does not hold; empty for a file that is no such table.
    """
    return [part for part in KIND_TABLES.get(relative, ()) if part not in source]


def violations() -> list[str]:
    """Returns `path:line: message` for every policy table that would list every record type."""
    found = []
    for path in sorted(SRC.rglob("*.tsx")):
        if path.name.endswith((".stories.tsx", ".test.tsx")):
            continue
        source = path.read_text(encoding="utf-8")
        relative = path.relative_to(SRC).as_posix()
        found += [f"{relative}: a table by kind of policy keeps its general row and Add; missing `{part}`." for part in kind_table_violations(relative, source)]
        for number in element_violations(source):
            found.append(f"{relative}:{number}: pass `given`, or state `policy-table-exempt: <reason>`.")
        for number in add_type_violations(source):
            found.append(f"{relative}:{number}: a screen with `AddRecordType` uses `useAddedTypes` and `UnsavedBadge`.")
    return found


def main() -> int:
    """Prints each offending line and exits 1 when there is any."""
    found = violations()
    for item in found:
        print(item)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
