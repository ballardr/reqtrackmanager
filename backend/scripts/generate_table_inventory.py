"""
Module: generate_table_inventory

Writes the table inventory of `docs/solution-architecture.md` ("Database structure"): every database table, grouped by
the model file or module that owns it.

Responsibilities:
- Read the tables from the SQLAlchemy metadata, so the inventory cannot omit one.
- Replace only the text between the `BEGIN GENERATED TABLES` and `END GENERATED TABLES` markers; `--check` fails when the
  committed inventory is stale.

Design decisions:
- A core table is grouped by its file in `app/models/`, a module's table by its module, because those are the places a
  reader opens next.
- Output is sorted and carries no timestamp, so a difference means a real change.

External dependencies: the module registry (importing it loads every module's models) and `app.database.Base`.

Usage (from `backend/`): `python scripts/generate_table_inventory.py [--check]`
"""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))  # make `app` importable when run as a script

import app.models  # noqa: E402, F401  (registers the core tables)
from app.database import Base  # noqa: E402
from app.modules.registry import get_module_registry  # noqa: E402

DOCUMENT = BACKEND.parent / "docs" / "solution-architecture.md"
BEGIN = "<!-- BEGIN GENERATED TABLES: python scripts/generate_table_inventory.py (from backend/) -->"
END = "<!-- END GENERATED TABLES -->"


def owners() -> dict[str, list[str]]:
    """
    Groups every table by its owner.

    Returns:
        Sorted table names by owner: `Core: <model file>` or `Module: <module name>`, core groups first.
    """
    names = {key: definition.name for key, definition in get_module_registry().items()}
    groups: dict[str, set[str]] = defaultdict(set)
    for mapper in Base.registry.mappers:
        parts = mapper.class_.__module__.split(".")
        owner = f"Module: {names.get(parts[2], parts[2])}" if parts[1] == "modules" else f"Core: `{parts[-1]}`"
        groups[owner].add(str(mapper.local_table.description))
    grouped = set().union(*groups.values())
    unowned = set(Base.metadata.tables) - grouped
    if unowned:
        groups["Association tables"] = unowned
    return {owner: sorted(tables) for owner, tables in sorted(groups.items())}


def render() -> str:
    """
    Renders the inventory.

    Returns:
        The Markdown between and including the markers.
    """
    lines = [BEGIN, "", f"{len(Base.metadata.tables)} tables.", "", "| Owner | Tables |", "| --- | --- |"]
    lines += [f"| {owner} | {', '.join(f'`{table}`' for table in tables)} |" for owner, tables in owners().items()]
    return "\n".join([*lines, "", END])


def merged(current: str, generated: str) -> str:
    """
    Puts the generated inventory in place of the committed one.

    Args:
        current: The document's text.
        generated: The output of `render`.

    Returns:
        The document with only the generated region replaced.

    Raises:
        ValueError: If the document has no markers.
    """
    start, end = current.index(BEGIN), current.index(END)
    return current[:start] + generated + current[end + len(END) :]


def main() -> int:
    """
    Writes the inventory, or compares it with `--check`.

    Returns:
        The exit code: 1 when `--check` finds a stale inventory.
    """
    current = DOCUMENT.read_text()
    wanted = merged(current, render())
    if "--check" not in sys.argv[1:]:
        DOCUMENT.write_text(wanted)
        return 0
    if current != wanted:
        print("The table inventory is stale: run python scripts/generate_table_inventory.py from backend/", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
