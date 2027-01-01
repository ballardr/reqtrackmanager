"""
Module: routers.record_tables

The generic table routes of every record type, one set for all of them:

- `GET  /api/v1/projects/{project_id}/records/{record_type}/columns`: the type's columns and import rules.
- `GET  /api/v1/projects/{project_id}/records/{record_type}/export`: the list as CSV, with the list's own filters.
- `POST /api/v1/projects/{project_id}/records/{record_type}/import`: create and update records from the CSV an
  export writes; a preview unless `dry_run=false`.
- `GET  /api/v1/projects/{project_id}/records/{record_type}/grid`: the list's rows and columns for the bulk edit
  grid, with the list's own filters.
- `PATCH /api/v1/projects/{project_id}/records/{record_type}/rows/{code}`: saves the changed cells of one grid row
  through the type's own update path.
- `POST /api/v1/projects/{project_id}/records/{record_type}/rows/{code}/copy`: a new draft record that starts from
  the content of one of the project's own records (`services.record_copy`).
- `GET  /api/v1/projects/{project_id}/records/{record_type}/extensions`: the named filters and read-only columns
  modules add to the list (`services.record_extensions`), with the values of the records asked about.

Access: a project member holding the type's `view` permission, with the type's module on for the project.
An import additionally needs what the type's own create and update endpoints need (checked per row kind in
`services.record_tables`). Which columns may leave or enter is decided in one place
(`services.record_tables.resolve_export_columns`); nothing here knows a record type.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.project import Project
from app.models.user import User
from app.modules.registry import RecordColumn
from app.schemas.record_tables import (
    ColumnChangeOut,
    ContributedCellOut,
    ContributedColumnOut,
    ContributedReferenceOut,
    CopyTargetOut,
    ExtensionRowOut,
    GridColumnOut,
    GridRowOut,
    GridRowUpdate,
    ImportResultOut,
    RecordColumnOut,
    RecordColumnsOut,
    RecordCopyIn,
    RecordCopyOut,
    RecordExtensionsOut,
    RecordFilterOut,
    RecordGridOut,
    RowResultOut,
)
from app.services import heavy_work, reading_terms, record_extensions, record_summaries
from app.services.downloads import filename_safe
from app.services.list_sort import ListSort, list_sort
from app.services.project_scope import ProjectScope
from app.services.rbac import require_project_view
from app.services.record_copy import copy_capability, copy_record, copy_target
from app.services.record_policy import TagDecision, tag_decisions
from app.services.record_tables import (
    CODE_COLUMN,
    MAX_GRID_ROWS,
    MAX_IMPORT_BYTES,
    MAX_IMPORT_ROWS,
    GridRow,
    ImportResult,
    audit_export,
    build_grid,
    build_table,
    creatable_record_types,
    grid_editable,
    import_capability,
    may_import,
    provider_for,
    require_view,
    resolve_export_columns,
    run_import,
    split_params,
    table_csv,
    update_row,
)
from app.services.request_memo import memoized_reads
from app.services.tags import TagFilter

router = APIRouter(prefix="/api/v1/projects/{project_id}/records/{record_type}", tags=["record-tables"])


def _project(db: Session, project_id: UUID) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    return project


def columns_out(
    label: str, columns: list[RecordColumn], kept: list[RecordColumn], omitted: list[str], decisions: dict[str, TagDecision],
    *, reason: str | None, can_import: bool, filter_params: frozenset[str], copy_reason: str | None, can_copy: bool,
    target: tuple[str, str] | None = None,
) -> RecordColumnsOut:
    """The columns listing both tiers answer (`RecordColumnsOut`): every column, which the policy lets through, and the import rules."""
    kept_keys = {c.key for c in kept}
    return RecordColumnsOut(
        label=label,
        columns=[
            RecordColumnOut(key=CODE_COLUMN, label="Code", kind="text", importable=False, editable=False, required=False,
                            sensitivity="none", included=True),
            *(
                RecordColumnOut(
                    key=c.key, label=c.label, kind=c.kind, importable=c.importable, editable=c.editable, required=c.required,
                    sensitivity=c.sensitivity, included=c.key in kept_keys,
                    choices=list(c.choices) if c.choices is not None else None,
                )
                for c in columns
            ),
        ],
        omitted_sensitivity=omitted,
        omitted_reasons={tag: decisions[tag].reason or "" for tag in omitted},
        importable=reason is None,
        can_import=reason is None and can_import,
        not_importable_reason=reason,
        copyable=copy_reason is None,
        can_copy=copy_reason is None and can_copy,
        not_copyable_reason=copy_reason,
        copy_target=CopyTargetOut(key=target[0], label=target[1]) if target is not None and copy_reason is None else None,
        filter_params=sorted(filter_params),
        max_rows=MAX_IMPORT_ROWS,
        max_bytes=MAX_IMPORT_BYTES,
    )


def import_result_out(result: ImportResult) -> ImportResultOut:
    """The API shape of an import's preview or outcome (`ImportResultOut`), shared by both tiers' import routes."""
    return ImportResultOut(
        applied=result.applied, created=result.count("create"), updated=result.count("update"),
        unchanged=result.count("unchanged"), failed=result.count("error"),
        rows=[
            RowResultOut(
                row=r.row, action=r.action, code=r.code, message=r.message,
                changes=[ColumnChangeOut(column=c.column, label=c.label, before=c.before, after=c.after) for c in r.changes],
            )
            for r in result.rows
        ],
        ignored_columns=result.ignored_columns, omitted_sensitivity=result.omitted, error_csv=result.error_csv,
    )


@router.get("/columns", response_model=RecordColumnsOut)
def record_columns(
    project_id: UUID, record_type: str, current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> RecordColumnsOut:
    """The columns of `record_type`'s table, which of them the policy lets through, and whether it can be imported."""
    project = _project(db, project_id)
    provider = provider_for(db, project, record_type)
    require_view(db, current_user, project, record_type)
    columns = list(provider.columns(db, project))
    kept, omitted = resolve_export_columns(
        db, current_user, columns, organization_id=project.organization_id, project_id=project.id, purpose="export",
    )
    reason = import_capability(provider, record_type)
    copy_reason = copy_capability(provider, record_type)
    return columns_out(
        provider.label, columns, kept, omitted, tag_decisions(db, current_user, project.organization_id, project.id),
        reason=reason, can_import=reason is None and may_import(db, current_user, project, record_type, provider),
        filter_params=provider.filter_params, copy_reason=copy_reason,
        can_copy=copy_reason is None and record_type in creatable_record_types(db, current_user, project, [record_type]),
        target=copy_target(record_type, columns),
    )


@router.get("/extensions", response_model=RecordExtensionsOut, dependencies=[Depends(memoized_reads)])
def record_extensions_for(
    project_id: UUID, record_type: str,
    record_id: list[UUID] = Query([], max_length=MAX_GRID_ROWS, description="The records to report values and matches for."),
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> RecordExtensionsOut:
    """The named filters and contributed columns of the list, with the values of the records named.

    A record the project does not hold is absent from `rows`. A contributed cell names only records the caller may see.

    Raises:
        HTTPException: 404 the type or project is not found or the module is off; 403 no `view` permission.
    """
    project = _project(db, project_id)
    provider_for(db, project, record_type)
    require_view(db, current_user, project, record_type)
    ids = list(record_summaries.read_summaries(db, project.id, record_type, record_id)) if record_id else []
    filters = record_extensions.filters_for(db, project.id, record_type)
    columns, values = record_extensions.contributed_values(db, project, record_type, ids, current_user.id)
    flags = {f.key: f.matching(db, project.id, record_type, ids) if ids else set() for f in filters}
    return RecordExtensionsOut(
        filters=[RecordFilterOut(key=f.key, label=f.label, badge=f.badge, description=f.description) for f in filters],
        columns=[ContributedColumnOut(key=c.key, label=c.label) for c in columns],
        rows={
            i: ExtensionRowOut(
                cells={
                    key: ContributedCellOut(
                        references=[
                            ContributedReferenceOut(
                                artefact_type=r.artefact_type, record_id=r.record_id, text=r.text, project_id=r.project_id,
                            )
                            for r in cell.references
                        ],
                        hidden=cell.hidden,
                    )
                    for key, cell in values.get(i, {}).items()
                },
                flags=[key for key, matched in flags.items() if i in matched],
            )
            for i in ids
        },
    )


@router.get("/export")
def export_records(
    project_id: UUID, record_type: str, request: Request,
    tag_filter: TagFilter = Depends(), project_scope: ProjectScope = Depends(), sort_by: ListSort = Depends(list_sort),
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> Response:
    """The list as a CSV that re-imports (`POST .../import`), narrowed by the list's own filters.

    The query string carries the same filter parameters as the type's list endpoint (`tag`, `tag_mode` and
    `project_scope` for every type; the rest are the type's own, listed by `.../columns`). A parameter the type
    cannot honour is refused rather than ignored, so a filtered-looking screen never downloads everything.
    `sort` and `order` give the list's order (code, title, created, modified or a column); the default is code
    ascending, and a key the type does not offer is ignored.

    Raises:
        HTTPException: 404 the type or project is not found or the module is off; 403 no `view` permission;
            422 an unsupported filter.
    """
    project = _project(db, project_id)
    provider = provider_for(db, project, record_type)
    require_view(db, current_user, project, record_type)
    filters = split_params(provider, request.query_params.multi_items())
    heavy_work.begin(project.organization_id, "export")
    table = build_table(
        db, current_user, project, record_type, provider, filters=filters, tag_filter=tag_filter, project_scope=project_scope,
        sort=sort_by,
    )
    audit_export(db, current_user, project, record_type, table, "csv")
    stem = f"{filename_safe(project.name, fallback='project')}-{filename_safe(reading_terms.type_name(record_type, provider.label).lower())}"
    headers = {
        "Content-Disposition": f'attachment; filename="{stem}.csv"',
        "X-Omitted-Sensitivity": ",".join(table.omitted),
        "X-Record-Count": str(len(table.rows)),
    }
    return Response(content=table_csv(table), media_type="text/csv", headers=headers)


@router.post("/import", response_model=ImportResultOut)
async def import_records(
    project_id: UUID, record_type: str, file: UploadFile = File(...),
    dry_run: bool = Query(True, description="Report what would change without writing anything."),
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> ImportResultOut:
    """Creates and updates records from a CSV: a row with a `code` updates that record, a blank `code` creates one.

    A preview (the default) runs every row through the type's own create or update path and rolls it all back,
    so what it reports is what an apply would do. An apply commits the valid rows and returns the failed ones as
    a CSV to fix and upload again.

    Raises:
        HTTPException: 404 the type or project is not found or the module is off; 403 no `view`, create or
            update permission; 413 over 5 MB or 5,000 rows; 422 a malformed file or a type that cannot be imported.
    """
    project = _project(db, project_id)
    provider = provider_for(db, project, record_type)
    require_view(db, current_user, project, record_type)
    if import_capability(provider, record_type) is not None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, import_capability(provider, record_type))
    data = await file.read(MAX_IMPORT_BYTES + 1)
    await run_in_threadpool(heavy_work.begin, project.organization_id, "import")
    result = await run_in_threadpool(
        run_import, db, current_user, project, record_type, provider, data, apply=not dry_run,
    )
    return import_result_out(result)


def _grid_row_out(row: GridRow) -> GridRowOut:
    return GridRowOut(id=row.id, code=row.code, cells=row.cells, read_only=row.read_only, locks=row.locks, project_id=row.project_id)


@router.get("/grid", response_model=RecordGridOut)
def record_grid(
    project_id: UUID, record_type: str, request: Request,
    tag_filter: TagFilter = Depends(), project_scope: ProjectScope = Depends(), sort_by: ListSort = Depends(list_sort),
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> RecordGridOut:
    """The list as rows of cells for the bulk edit grid, narrowed by the list's own filters (as `.../export` is).

    The columns the personal-data policy leaves out are absent, as in the export. At most 500 rows are returned;
    `truncated` says when the filters matched more.

    Raises:
        HTTPException: 404 the type or project is not found or the module is off; 403 no `view` permission;
            422 an unsupported filter.
    """
    project = _project(db, project_id)
    provider = provider_for(db, project, record_type)
    require_view(db, current_user, project, record_type)
    filters = split_params(provider, request.query_params.multi_items())
    grid = build_grid(
        db, current_user, project, record_type, provider, filters=filters, tag_filter=tag_filter, project_scope=project_scope,
        sort=sort_by,
    )
    return RecordGridOut(
        label=reading_terms.type_name(record_type, provider.label),
        title_column=provider.title_column,
        columns=[
            GridColumnOut(
                key=c.key, label=c.label, kind=c.kind, editable=grid_editable(c), required=c.required,
                choices=list(c.choices) if c.choices is not None else None,
            )
            for c in grid.columns
        ],
        rows=[_grid_row_out(r) for r in grid.rows], total=grid.total, truncated=grid.truncated, max_rows=MAX_GRID_ROWS,
        can_edit=grid.can_edit, omitted_sensitivity=grid.omitted,
    )


@router.patch("/rows/{code}", response_model=GridRowOut)
def save_grid_row(
    project_id: UUID, record_type: str, code: str, payload: GridRowUpdate,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> GridRowOut:
    """Saves the changed cells of one record through the type's own update path (version lock, validation, approval
    gate and audit event) and returns the row as the grid shows it. A cell someone else changed since the grid
    loaded it (`expected`) is refused, not overwritten.

    Raises:
        HTTPException: 404 the type, project or record is not found; 403 no `view` or update permission;
            409 a cell changed meanwhile, or the record is locked; 422 a refused value or a column the grid cannot edit.
    """
    project = _project(db, project_id)
    provider = provider_for(db, project, record_type)
    require_view(db, current_user, project, record_type)
    return _grid_row_out(update_row(db, current_user, project, record_type, provider, code, payload.cells, payload.expected))


@router.post("/rows/{code}/copy", response_model=RecordCopyOut, status_code=status.HTTP_201_CREATED)
def copy_row(
    project_id: UUID, record_type: str, code: str, payload: RecordCopyIn | None = None,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> RecordCopyOut:
    """Copies one of the project's own records into a new draft: its content, tags and places, never its comments, links,
    status, approval or versions. The copy's title is `title`, else the source's with " (copy)".

    Raises:
        HTTPException: 404 the type, project or record is not found or the module is off; 403 no `view` or create
            permission; 422 a type that cannot be copied or a value that cannot be copied; 409 the database refuses it.
    """
    project = _project(db, project_id)
    provider = provider_for(db, project, record_type)
    require_view(db, current_user, project, record_type)
    copied = copy_record(
        db, current_user, project, record_type, provider, code, title=payload.title if payload is not None else None,
        overrides=payload.overrides if payload is not None else None,
    )
    return RecordCopyOut(
        id=copied.id, code=copied.code, artefact_type=copied.artefact_type, omitted_sensitivity=copied.omitted_sensitivity,
        tags=copied.tags, places=copied.places,
    )
