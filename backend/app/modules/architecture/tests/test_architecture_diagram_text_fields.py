"""Tests that every stored column behind a drawn diagram is either carried by the diagram text format or listed as left out
with a reason, so a column added later cannot be missed silently."""

from __future__ import annotations

from app.database import Base
from app.modules.architecture import models  # noqa: F401  (registers the tables)
from app.modules.architecture.diagram_text_fields import FIELDS, SYSTEM_COLUMNS, UNREAD_TABLES


def _columns(table: str) -> set[str]:
    return {c.name for c in Base.metadata.tables[table].columns} - SYSTEM_COLUMNS


def test_every_column_is_carried_or_left_out_with_a_reason() -> None:
    for table, (covered, excluded) in FIELDS.items():
        columns = _columns(table)
        assert not (set(covered) & set(excluded)), f"{table}: a column is both carried and left out"
        missing = columns - set(covered) - set(excluded)
        assert not missing, f"{table}: say whether the text format carries {sorted(missing)} or why it does not (diagram_text_fields.py)"
        unknown = (set(covered) | set(excluded)) - columns
        assert not unknown, f"{table}: {sorted(unknown)} is not a column"
        assert all(reason.strip() for reason in excluded.values()), f"{table}: a left out column needs its reason"


def test_every_table_behind_a_diagram_is_accounted_for() -> None:
    diagram_tables = {
        name for name in Base.metadata.tables
        if name.startswith("architecture_") and any(word in name for word in ("diagram", "state", "transition", "note", "port", "realisation"))
    }
    named = set(FIELDS) | set(UNREAD_TABLES)
    assert diagram_tables <= named, f"List {sorted(diagram_tables - named)} in diagram_text_fields.py"
    assert all(reason.strip() for reason in UNREAD_TABLES.values())
