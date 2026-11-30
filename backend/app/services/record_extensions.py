"""
Module: services.record_extensions

The named list filters and read-only columns that modules add to every record type's lists
(`ModuleDefinition.record_list_filters`, `record_column_contributors`), resolved for a project.

Responsibilities:
- Say which filters and columns a project's list of one type offers (`filters_for`, `contributors_for`).
- Apply named filters to a list's records (`require_filters`, `matching_ids`).
- Read the contributed values of a list's records (`contributed_values`) and turn them into export columns
  (`TableColumns`, `import_columns`).

Design decisions:
- A filter or column applies to a project only while its module sub-component is in effect there. A request naming a
  filter that is not offered is refused rather than ignored, so a filtered-looking list is never unfiltered.
- An export adds only the contributed columns its rows use; an import recognises every column a contributor could
  have written and never writes it.
- Contributed cells name records by code. A record the viewer may not be shown is counted, never named.

Dependencies: `modules.registry`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.project import Project
from app.modules import registry
from app.modules.registry import RecordColumn, memoize_module_state
from app.modules.seams import ContributedCell, ContributedColumn, RecordColumnContributor, RecordListFilter

Values = dict[uuid.UUID, dict[str, ContributedCell]]


def _offered(db: Session, project_id: uuid.UUID, module_key: str, sub_component: str | None) -> bool:
    """Whether a registration of `module_key` is in effect for the project."""
    if sub_component is not None:
        return registry.is_module_subcomponent_enabled(db, project_id, module_key, sub_component)
    return registry.is_module_enabled_for_project(db, project_id, module_key)


def filters_for(db: Session, project_id: uuid.UUID, artefact_type: str) -> list[RecordListFilter]:
    """The named filters the project's list of `artefact_type` offers."""
    return [
        record_filter for module_key, record_filter in registry.get_record_list_filters().values()
        if record_filter.applies_to(artefact_type) and _offered(db, project_id, module_key, record_filter.sub_component)
    ]


def require_filters(
    db: Session, project_id: uuid.UUID, artefact_type: str, keys: Sequence[str],
) -> list[RecordListFilter]:
    """The filters named by `keys`, each of which the list must offer.

    Raises:
        HTTPException: 422 for a filter the list does not offer.
    """
    if not keys:
        return []
    offered = {f.key: f for f in filters_for(db, project_id, artefact_type)}
    missing = sorted({k for k in keys if k not in offered})
    if missing:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"This list does not offer the filter(s): {', '.join(missing)}.",
        )
    return [offered[k] for k in dict.fromkeys(keys)]


def matching_ids(
    db: Session, project_id: uuid.UUID, artefact_type: str, filters: Sequence[RecordListFilter],
    record_ids: Sequence[uuid.UUID],
) -> set[uuid.UUID]:
    """The ids among `record_ids` that satisfy every filter."""
    wanted = set(record_ids)
    with memoize_module_state():  # a filter only reads
        for record_filter in filters:
            if not wanted:
                break
            wanted &= record_filter.matching(db, project_id, artefact_type, sorted(wanted))
    return wanted


def contributors_for(db: Session, project_id: uuid.UUID, artefact_type: str) -> list[RecordColumnContributor]:
    """The column contributors in effect for the project's list of `artefact_type`."""
    return [
        contributor for module_key, contributor in registry.get_record_column_contributors()
        if contributor.applies_to(artefact_type) and _offered(db, project_id, module_key, contributor.sub_component)
    ]


def contributed_values(
    db: Session, project: Project, artefact_type: str, record_ids: Sequence[uuid.UUID], user_id: uuid.UUID,
) -> tuple[list[ContributedColumn], Values]:
    """The contributed columns the records use, and their values.

    Args:
        db: Active session (read only).
        project: The request project.
        artefact_type: The type of every record.
        record_ids: The records.
        user_id: The viewer, whose access limits what a cell names.

    Returns:
        `(columns with a value in at least one record, {record id: {column key: cell}})`.
    """
    columns: list[ContributedColumn] = []
    values: Values = {}
    if not record_ids:
        return columns, values
    with memoize_module_state():  # a contributor only reads
        for contributor in contributors_for(db, project.id, artefact_type):
            found = contributor.values(db, project, artefact_type, record_ids, user_id)
            used = {key for cells in found.values() for key in cells}
            columns.extend(c for c in contributor.columns(db, project) if c.key in used)
            for record_id, cells in found.items():
                values.setdefault(record_id, {}).update(cells)
    return columns, values


def cell_text(cell: ContributedCell | None) -> str:
    """A contributed cell as a file or document writes it: the codes, then how many records are not shown."""
    if cell is None:
        return ""
    named = ", ".join(r.text for r in cell.references)
    if not cell.hidden:
        return named
    unseen = f"{cell.hidden} not shown"
    return f"{named} (+{unseen})" if named else f"({unseen})"


def _record_column(
    column: ContributedColumn, values: Mapping[uuid.UUID, Mapping[str, ContributedCell]],
    id_of: Callable[[Any], uuid.UUID],
) -> RecordColumn:
    return RecordColumn(
        column.key, column.label,
        lambda prepared, record: cell_text(values.get(id_of(record), {}).get(column.key)), kind="list",
    )


def table_columns(
    db: Session, project: Project, artefact_type: str, records: Sequence[Any], id_of: Callable[[Any], uuid.UUID],
    user_id: uuid.UUID,
) -> list[RecordColumn]:
    """The export-only columns of a table's records, one per contributed column they use."""
    columns, values = contributed_values(db, project, artefact_type, [id_of(r) for r in records], user_id)
    return [_record_column(c, values, id_of) for c in columns]


def import_columns(db: Session, project: Project, artefact_type: str) -> list[RecordColumn]:
    """Every contributed column an exported file may carry, as columns an import recognises and does not write."""
    return [
        RecordColumn(column.key, column.label, lambda prepared, record: "", kind="list")
        for contributor in contributors_for(db, project.id, artefact_type)
        for column in contributor.columns(db, project)
    ]
