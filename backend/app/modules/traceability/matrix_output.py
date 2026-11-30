"""
Module: modules.traceability.matrix_output

Turns a matrix definition into what leaves the module: a page of a chain table or a grid for a screen, and the same as a
CSV, PDF, Word or spreadsheet file.

Responsibilities:
- Generate a matrix for a person with the shared list filter applied to its first column (`generate`).
- Shape a page of it for the API (`chain_page`, `grid_page`) and as a document or table file (`export_result`).

Design decisions:
- A file follows the personal-data policy of record exports: where a record type's title is a column the person may not
  export (`services.record_tables.resolve_export_columns`), the file names its records by code only and says so.
- A cell is words as well as layout: an inherited link, a gap and records not shown are written out, so a printed or
  plain-text copy loses nothing.
- Limits bound the work of a worker: a screen page holds at most `MAX_PAGE_ROWS` rows, a document or table file a fixed
  number of rows and, for a grid, of cells; beyond them the request is refused with what to do instead.

Dependencies: `matrix_view`, `matrix_definition`, `services.record_tables`, `services.report_framework`,
`services.tags`, `services.project_scope`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules import registry
from app.modules.traceability import matrix_view
from app.modules.traceability._shared import TRACEABILITY_MATRICES, TRACEABILITY_MODULE_KEY
from app.modules.traceability.matrix_definition import Level, Matrix
from app.modules.traceability.matrix_schemas import (
    ChainCellOut,
    ChainOut,
    GridCellOut,
    GridOut,
    MatrixColumnOut,
    MatrixRecordOut,
)
from app.services.permissions import encode_permission
from app.services.project_scope import ProjectScope
from app.services.rbac import get_effective_permissions, permission_satisfied
from app.services.record_tables import resolve_export_columns
from app.services.report_framework import DOCUMENT_FORMATS, ReportMetric, ReportResult, ReportSection
from app.services.tags import TagFilter

MAX_PAGE_ROWS = 500
MAX_GRID_COLUMNS = 1000
MAX_DOCUMENT_ROWS = 5000
MAX_DOCUMENT_COLUMNS = 40
MAX_TABLE_ROWS = 50000
MAX_TABLE_CELLS = 250000
REPORT_KEY = "traceability-matrix"
GAP = "—"
TITLES_WITHHELD_NOTE = (
    "Some records are named by code only: their titles hold personal data that your organisation's policy leaves out, or "
    "you do not hold the permission to export it."
)


def level_label(level: Level) -> str:
    """The column's own heading, or one naming its record types: `Requirement (Verification) or Action`."""
    if level.label:
        return level.label
    named = []
    for target in level.targets:
        label = registry.get_artefact_type_label(target.artefact_type)
        named.append(f"{label} ({target.subtype})" if target.subtype else label)
    return " or ".join(named)


def rows_label(matrix: Matrix) -> str:
    """The first column's heading."""
    label = registry.get_artefact_type_label(matrix.rows.artefact_type)
    return f"{label} ({matrix.rows.subtype})" if matrix.rows.subtype else label


def column_headings(matrix: Matrix) -> list[MatrixColumnOut]:
    """Every column of a chain table."""
    return [
        MatrixColumnOut(label=rows_label(matrix), artefact_types=[matrix.rows.artefact_type]),
        *(
            MatrixColumnOut(label=level_label(level), artefact_types=list(dict.fromkeys(t.artefact_type for t in level.targets)))
            for level in matrix.levels
        ),
    ]


def require_view(db: Session, user: User, project: Project, artefact_type: str) -> None:
    """Raises 403 unless the caller may read the first column's record type in the project."""
    held = get_effective_permissions(db, user.id, project_id=project.id)
    if not permission_satisfied(held, encode_permission(artefact_type, "view")):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission to view these records.")


@dataclass
class Generated:
    """A matrix generated for a person.

    Attributes:
        matrix: The definition.
        walk: Its links.
        scope: The request project's naming scope.
        projects: The projects whose records are in it, the request project first.
    """

    matrix: Matrix
    walk: matrix_view.Walk
    scope: matrix_view.NamingScope
    projects: list[Project]


def generate(
    db: Session, user: User, project: Project, matrix: Matrix, tag_filter: TagFilter, project_scope: ProjectScope, *,
    gaps_only_rows: bool = False,
) -> Generated:
    """Generates `matrix` as `user` may see it, with the list filter applied to the first column.

    Args:
        db: Active session (read only).
        user: The viewer.
        project: The project.
        matrix: The definition.
        tag_filter: The shared list filter (tags, components, references and named filters such as orphans).
        project_scope: The shared nested-project scope: a widened one adds the first-column records of related projects
            the user can read, each walked from its own project.
        gaps_only_rows: Keep only first-column records with no linked record in the second column (a grid's gaps).

    Raises:
        HTTPException: 403 without `view` on the first column's record type; 422 for a filter the list does not offer.
    """
    require_view(db, user, project, matrix.rows.artefact_type)
    projects = project_scope.readable_projects(
        db, project, user.id, matrix.rows.artefact_type, gate=(TRACEABILITY_MODULE_KEY, TRACEABILITY_MATRICES),
    )
    # The request project's naming scope reaches every project of a widened one, so the walks share it and expand a
    # record they all reach once. A scope cut off by the related-project limit is not shared: each walk then names
    # records from its own project's position.
    scope = matrix_view.NamingScope(db, projects[0], user.id)
    shared = matrix_view.Expanded() if len(projects) > 1 and not scope.resolver.related_truncated else None
    walks: list[matrix_view.Walk] = []
    for owner in projects:
        roots = matrix_view.row_records(db, owner, matrix.rows)
        roots = tag_filter.keep(db, owner.id, matrix.rows.artefact_type, roots, id_of=lambda s: s.id)
        own = scope if shared is not None or owner.id == projects[0].id else matrix_view.NamingScope(db, owner, user.id)
        walks.append(matrix_view.walk(db, owner, matrix, roots, own, shared))
    found = matrix_view.merge(walks)
    if gaps_only_rows:
        step = found.steps[0]
        found.roots = [r for r in found.roots if not step.hops.get(r) and not step.hidden.get(r)]
    return Generated(matrix, found, scope, projects)


def _record_out(record: matrix_view.Record) -> MatrixRecordOut:
    return MatrixRecordOut(
        artefact_type=record.node.artefact_type, record_id=record.node.record_id, code=record.code, title=record.title,
        status=record.status, project_id=record.project_id,
    )


def chain_page(
    db: Session, project: Project, generated: Generated, *, offset: int, limit: int, gaps_only: bool,
) -> ChainOut:
    """A page of the chain table."""
    found = generated.walk
    rows = found.chain_rows(offset=offset, limit=limit, gaps_only=gaps_only)
    named = matrix_view.records(
        db, project, found, generated.scope, [c.node for row in rows for c in row if c.node is not None],
    )
    return ChainOut(
        columns=column_headings(generated.matrix),
        rows=[
            [
                ChainCellOut(
                    record=None if cell.node is None else _record_out(named[cell.node]), inherited=cell.inherited,
                    phrases=list(cell.phrases), not_shown=cell.not_shown,
                )
                for cell in row
            ]
            for row in rows
        ],
        total_rows=found.chain_total(gaps_only=gaps_only), gap_rows=found.chain_total(gaps_only=True),
        first_column_records=len(found.roots), offset=offset,
    )


def _grid(db: Session, user: User, project: Project, generated: Generated) -> matrix_view.Grid:
    """The grid of a generated matrix.

    Raises:
        HTTPException: 422 for a matrix with more than one further column.
    """
    if len(generated.matrix.levels) != 1:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "A grid shows a matrix of two columns; show this one as a chain table.",
        )
    held = get_effective_permissions(db, user.id, project_id=project.id)
    return matrix_view.grid(
        db, generated.projects, generated.matrix, generated.walk,
        lambda artefact_type: permission_satisfied(held, encode_permission(artefact_type, "view")),
    )


def grid_page(db: Session, user: User, project: Project, generated: Generated, *, offset: int, limit: int) -> GridOut:
    """A page of rows of the grid, with at most `MAX_GRID_COLUMNS` columns."""
    found = _grid(db, user, project, generated)
    rows = found.rows[offset:offset + limit]
    columns = found.columns[:MAX_GRID_COLUMNS]
    named = matrix_view.records(db, project, generated.walk, generated.scope, [*rows, *columns])
    row_index = {node: i for i, node in enumerate(rows)}
    column_index = {node: i for i, node in enumerate(columns)}
    return GridOut(
        columns_label=level_label(generated.matrix.levels[0]),
        rows=[_record_out(named[n]) for n in rows], columns=[_record_out(named[n]) for n in columns],
        cells=sorted(
            (
                GridCellOut(row=row_index[r], column=column_index[c], inherited=not hop.authored, phrases=list(hop.phrases))
                for (r, c), hop in found.cells.items() if r in row_index and c in column_index
            ),
            key=lambda cell: (cell.row, cell.column),
        ),
        not_shown={row_index[r]: count for r, count in found.not_shown.items() if r in row_index},
        unreadable_types=list(found.unreadable_types), total_rows=len(found.rows), total_columns=len(found.columns),
        offset=offset, truncated=len(found.columns) > MAX_GRID_COLUMNS,
    )


# --- files -----------------------------------------------------------------------------------------


def _titles_withheld(db: Session, user: User, project: Project, artefact_types: set[str]) -> set[str]:
    """The record types whose title this person's file may not carry."""
    providers = registry.get_record_table_providers()
    withheld: set[str] = set()
    for artefact_type in artefact_types:
        provider = providers.get(artefact_type)
        if provider is None:
            continue
        title = next((c for c in provider.columns(db, project) if c.key == provider.title_column), None)
        if title is None or title.sensitivity == "none":
            continue
        kept, _omitted = resolve_export_columns(
            db, user, [title], organization_id=project.organization_id, project_id=project.id, purpose="export",
        )
        if not kept:
            withheld.add(artefact_type)
    return withheld


def _text(record: matrix_view.Record, withheld: set[str]) -> str:
    """A record as a file's cell names it."""
    if record.node.artefact_type in withheld:
        # A type with no code is named by its title, which is the withheld part.
        return record.code if record.title else "(withheld)"
    return f"{record.code} {record.title}".strip()


def _check_size(rows: int, columns: int, fmt: str) -> None:
    """Refuses a file beyond what one request lays out.

    Raises:
        HTTPException: 413 with how to get the matrix.
    """
    if fmt in DOCUMENT_FORMATS and (rows > MAX_DOCUMENT_ROWS or columns > MAX_DOCUMENT_COLUMNS):
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            f"A document is laid out for at most {MAX_DOCUMENT_ROWS} rows and {MAX_DOCUMENT_COLUMNS} columns. Narrow the "
            "filters, or download the CSV.",
        )
    if rows > MAX_TABLE_ROWS or rows * columns > MAX_TABLE_CELLS:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            "This matrix is too large for one file. Narrow the filters, or show a grid as a chain table.",
        )


def export_result(
    db: Session, user: User, project: Project, generated: Generated, *, title: str, layout: str, fmt: str, gaps_only: bool,
) -> tuple[ReportResult, bool]:
    """The whole matrix as a report result, and whether any titles were left out.

    Args:
        db: Active session (read only).
        user: The person the file is for.
        project: The project.
        generated: The generated matrix.
        title: The matrix's name.
        layout: `chain` or `grid`.
        fmt: The file format, for its size limits.
        gaps_only: For a chain table, only the rows with a gap.

    Raises:
        HTTPException: 413 for a matrix too large for the format; 422 for a grid of more than two columns.
    """
    matrix, found = generated.matrix, generated.walk
    types = {matrix.rows.artefact_type, *(t.artefact_type for level in matrix.levels for t in level.targets)}
    withheld = _titles_withheld(db, user, project, types)
    notes: list[str] = []
    if layout == "grid":
        grid = _grid(db, user, project, generated)
        _check_size(len(grid.rows), len(grid.columns) + 1, fmt)
        named = matrix_view.records(db, project, found, generated.scope, [*grid.rows, *grid.columns])
        # Headings carry codes only; a column whose code is its withheld title says so instead.
        headings = [rows_label(matrix)]
        headings += ["(withheld)" if c.artefact_type in withheld and not named[c].title else named[c].code for c in grid.columns]
        if grid.not_shown:
            headings.append("Not shown")
        rows = []
        for row in grid.rows:
            cells = [_text(named[row], withheld)]
            for column in grid.columns:
                hop = grid.cells.get((row, column))
                cells.append("" if hop is None else ", ".join(hop.phrases) + ("" if hop.authored else " (inherited)"))
            if grid.not_shown:
                cells.append(str(grid.not_shown.get(row, "")))
            rows.append(cells)
        records_total = len(grid.rows)
    else:
        total = found.chain_total(gaps_only=gaps_only)
        _check_size(total, found.columns, fmt)
        chain = found.chain_rows(gaps_only=gaps_only)
        named = matrix_view.records(db, project, found, generated.scope, [c.node for r in chain for c in r if c.node is not None])
        headings = [c.label for c in column_headings(matrix)]
        rows = []
        for chain_row in chain:
            cells = []
            for cell in chain_row:
                if cell.node is None:
                    cells.append(f"({cell.not_shown} not shown)" if cell.not_shown else GAP)
                else:
                    cells.append(_text(named[cell.node], withheld) + (" (inherited)" if cell.inherited else ""))
            rows.append(cells)
        records_total = len(found.roots)
        if gaps_only:
            notes.append("Only the rows with a gap are listed.")
    shown_types = {n.artefact_type for n in named}
    if shown_types & withheld:
        notes.append(TITLES_WITHHELD_NOTE)
    if len(generated.projects) > 1:
        notes.append(f"The first column includes the records of {len(generated.projects) - 1} related project(s).")
    section = ReportSection(key="matrix", title=title, columns=headings, rows=rows)
    result = ReportResult(
        key=REPORT_KEY, title=title, scope_label=project.name, generated_at=datetime.now(UTC), notes=notes,
        sections=[section], metrics=[ReportMetric(rows_label(matrix), records_total), ReportMetric("Rows", len(rows))],
        eligible_projects=1,
    )
    return result, bool(shown_types & withheld)

