"""
Module: routers.org_record_tables

The generic table routes of the records an organisation owns (Strategies, Guiding
Principles, Personas, Stakeholders, Stakeholder groups), one set for every such type, under
`/api/v1/orgs/{organization_id}/`:
- `records/{record_type}/columns`: the type's columns and import rules.
- `records/{record_type}/export`: the organisation's own records as CSV, with the list's filters.
- `records/{record_type}/import`: create and update the organisation's own records from an exported CSV;
  a preview unless `dry_run=false`.
- `records/{record_type}/rows/{code}/copy`: a new draft record that starts from the content of one of the
  organisation's own records (`services.record_copy`).
- `reports/record-list`: the same table as a PDF, Word or CSV document.

Access: a member of the organisation with the type's module (and the sub-component its list needs) on;
404 otherwise. An import also needs what the organisation endpoints need to create and update the type
(`OrganizationRecordTable.can_create` / `can_update`). Which columns may leave or enter is the engine's one
rule (`resolve_export_columns`), with the organisation-level `export_personal_data` grant. Nothing here
knows a record type or module.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models.organization import Organization
from app.models.user import User
from app.modules.registry import RecordTableProvider, artefact_type_module
from app.routers.record_tables import columns_out, import_result_out
from app.schemas.record_tables import ImportResultOut, RecordColumnsOut, RecordCopyIn, RecordCopyOut
from app.services import heavy_work
from app.services.downloads import file_response, filename_safe
from app.services.list_sort import ListSort, list_sort
from app.services.rbac import check_pat_scope, require_org_access_and_module_enabled
from app.services.record_copy import copy_capability, copy_org_record, copy_target
from app.services.record_list_report import MAX_DOCUMENT_ROWS, REPORT_KEY, collect
from app.services.record_policy import tag_decisions
from app.services.record_tables import (
    MAX_IMPORT_BYTES,
    audit_export,
    build_org_table,
    import_capability,
    org_import_rights,
    org_may_import,
    org_provider_for,
    org_tier,
    require_org_member,
    resolve_export_columns,
    run_org_import,
    split_org_params,
    table_csv,
)
from app.services.report_document import resolve_branding
from app.services.report_framework import DOCUMENT_FORMATS, ReportFormat, render_result

router = APIRouter(prefix="/api/v1/orgs/{organization_id}", tags=["record-tables"])


def authorise(
    db: Session, user: User, request: Request, organization_id: UUID, record_type: str,
) -> tuple[Organization, RecordTableProvider]:
    """Resolves the organisation and the type's provider for a caller who may use the organisation's lists.

    Raises:
        HTTPException: 404 when the organisation, the type's organisation tier or its module is absent or off, or the
            caller holds no role in the organisation (all answered alike); 403 for a token scoped to another one.
    """
    organization = db.get(Organization, organization_id)
    if organization is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    definition = artefact_type_module(record_type)
    if definition is not None:
        require_org_access_and_module_enabled(db, user, organization_id, definition.key, request)
    else:
        check_pat_scope(request, organization_id)
        require_org_member(db, user, organization)
    return organization, org_provider_for(db, organization, record_type)


@router.get("/records/{record_type}/columns", response_model=RecordColumnsOut)
def org_record_columns(
    organization_id: UUID, record_type: str, request: Request,
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> RecordColumnsOut:
    """The columns of the organisation's own `record_type` table, which of them the policy lets through, and whether it can be imported."""
    organization, provider = authorise(db, current_user, request, organization_id, record_type)
    tier = org_tier(provider)
    columns = list(tier.columns(db, organization))
    kept, omitted = resolve_export_columns(db, current_user, columns, organization_id=organization.id, purpose="export")
    reason = import_capability(provider, record_type, organization=True)
    copy_reason = copy_capability(provider, record_type, organization=True)
    return columns_out(
        provider.label, columns, kept, omitted, tag_decisions(db, current_user, organization.id),
        reason=reason, can_import=reason is None and org_may_import(db, current_user, organization, record_type, tier),
        filter_params=tier.filter_params, copy_reason=copy_reason,
        can_copy=copy_reason is None and org_import_rights(db, current_user, organization, record_type, tier)[0],
        target=copy_target(record_type, columns),
    )


@router.get("/records/{record_type}/export")
def export_org_records(
    organization_id: UUID, record_type: str, request: Request, sort_by: ListSort = Depends(list_sort),
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> Response:
    """The organisation's own records as a CSV that re-imports (`POST .../import`), narrowed by the list's filters.

    A parameter the organisation list cannot honour is refused rather than ignored, so a filtered-looking screen
    never downloads everything.

    Raises:
        HTTPException: 404 the type, organisation or module is not found or off; 422 an unsupported filter.
    """
    organization, provider = authorise(db, current_user, request, organization_id, record_type)
    filters = split_org_params(provider, request.query_params.multi_items())
    heavy_work.begin(organization_id, "export")
    table = build_org_table(db, current_user, organization, record_type, provider, filters=filters, sort=sort_by)
    audit_export(db, current_user, organization, record_type, table, "csv")
    stem = f"{filename_safe(organization.name, fallback='organisation')}-{filename_safe(provider.label.lower())}"
    headers = {
        "Content-Disposition": f'attachment; filename="{stem}.csv"',
        "X-Omitted-Sensitivity": ",".join(table.omitted),
        "X-Record-Count": str(len(table.rows)),
    }
    return Response(content=table_csv(table), media_type="text/csv", headers=headers)


@router.post("/records/{record_type}/import", response_model=ImportResultOut)
async def import_org_records(
    organization_id: UUID, record_type: str, request: Request, file: UploadFile = File(...),
    dry_run: bool = Query(True, description="Report what would change without writing anything."),
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> ImportResultOut:
    """Creates and updates the organisation's own records from a CSV: a row with a `code` updates that record, a blank one creates.

    A preview (the default) runs every row through the organisation endpoints' own create or update path and rolls
    it all back; an apply commits the valid rows and returns the failed ones as a CSV to fix and upload again. A
    code that names a project's record, or another organisation's, is a row error.

    Raises:
        HTTPException: 404 the type, organisation or module is not found or off; 403 no create or update permission;
            413 over 5 MB or 5,000 rows; 422 a malformed file or a type that cannot be imported.
    """
    organization, provider = authorise(db, current_user, request, organization_id, record_type)
    reason = import_capability(provider, record_type, organization=True)
    if reason is not None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, reason)
    data = await file.read(MAX_IMPORT_BYTES + 1)
    await run_in_threadpool(heavy_work.begin, organization_id, "import")
    result = await run_in_threadpool(run_org_import, db, current_user, organization, record_type, provider, data, apply=not dry_run)
    return import_result_out(result)


@router.post("/records/{record_type}/rows/{code}/copy", response_model=RecordCopyOut, status_code=status.HTTP_201_CREATED)
def copy_org_row(
    organization_id: UUID, record_type: str, code: str, request: Request, payload: RecordCopyIn | None = None,
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> RecordCopyOut:
    """Copies one of the organisation's own records into a new draft: its content and tags, never its comments, links,
    status, approval or versions. The copy's title is `title`, else the source's with " (copy)".

    Raises:
        HTTPException: 404 the type, organisation, record or module is not found or off; 403 no create permission;
            422 a type that cannot be copied or a value that cannot be copied; 409 the database refuses it.
    """
    organization, provider = authorise(db, current_user, request, organization_id, record_type)
    copied = copy_org_record(
        db, current_user, organization, record_type, provider, code, title=payload.title if payload is not None else None,
        overrides=payload.overrides if payload is not None else None,
    )
    return RecordCopyOut(
        id=copied.id, code=copied.code, artefact_type=copied.artefact_type, omitted_sensitivity=copied.omitted_sensitivity,
        tags=copied.tags, places=copied.places,
    )


@router.get(f"/reports/{REPORT_KEY}", responses={200: {"content": {"application/pdf": {}, "text/csv": {}}}})
def org_record_list_report(
    organization_id: UUID, request: Request,
    record_type: str = Query(..., description="The record type to list, e.g. `strategy`."),
    format: ReportFormat = Query("pdf", description="pdf, docx, html, odt, csv, xlsx or ods."),
    sort_by: ListSort = Depends(list_sort),
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> Response:
    """The organisation's own records of `record_type` as a document or spreadsheet, with the list's filters.

    `csv` is the file the export route writes (it re-imports); every file is audited as an export.

    Raises:
        HTTPException: 404 the type, organisation or module is not found or off; 413 a PDF or Word of more than
            `MAX_DOCUMENT_ROWS` rows (use `csv` or narrow the filters); 422 an unsupported filter or format.
    """
    organization, provider = authorise(db, current_user, request, organization_id, record_type)
    if format == "json":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Use pdf, docx, html, odt, csv, xlsx or ods.")
    filters = split_org_params(provider, [(k, v) for k, v in request.query_params.multi_items() if k != "record_type"])
    heavy_work.begin(organization_id, "export")
    table = build_org_table(db, current_user, organization, record_type, provider, filters=filters, sort=sort_by)
    if format in DOCUMENT_FORMATS and len(table.rows) > MAX_DOCUMENT_ROWS:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            f"This list has {len(table.rows)} rows, more than a document is laid out for ({MAX_DOCUMENT_ROWS}). "
            "Narrow the filters or download the CSV.",
        )
    stem = f"{filename_safe(organization.name, fallback='organisation')}-{filename_safe(provider.label.lower())}"
    if format == "csv":
        content, ext = table_csv(table), "csv"
    else:
        result = collect(organization.name, provider.label, table)
        stem = f"{stem}-{REPORT_KEY}"
        rendered = render_result(result, format, branding=resolve_branding(db, organization))
        content, ext = rendered.content, rendered.extension
    audit_export(db, current_user, organization, record_type, table, ext)
    return file_response(content, stem, ext)
