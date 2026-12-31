"""
Module: routers.reports

Report generation: a single `POST /api/v1/projects/{project_id}/reports` endpoint generating a PDF (R-F-01),
Word (DOCX) or CSV (R-F-02) export of a project's requirements, selected via `ReportRequest.format` (the
formats differ only in output, not in data collection, so one parameterised endpoint holds a place for a
report-type or template parameter; see docs/decisions.md). Supports requirement filters (R-G-03),
organisation shared resource files rendered as additional report sections (R-G-04) and images embedded in
those Markdown sections via `report_document.resolve_report_images` (which performs the tenant-isolation
check before any image reaches the PDF).
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.file import FileAsset
from app.models.organization import Organization
from app.models.project import Project, ProjectCategory, ProjectComponent
from app.models.requirement import Requirement, RequirementVersion
from app.models.user import User
from app.schemas.report import ReportRequest
from app.services import heavy_work, record_extensions
from app.services import tags as tag_service
from app.services.audit import log_event
from app.services.codes import display_code
from app.services.downloads import file_response, filename_safe
from app.services.files import read_file
from app.services.list_sort import natural_key
from app.services.lookups import get_or_404, project_or_404
from app.services.placements import requirement_places
from app.services.rbac import require_project_view
from app.services.report_document import resolve_branding, resolve_report_images
from app.services.report_file_names import org_default_stem
from app.services.reports import (
    ReportRequirementRow,
    generate_csv_report,
    generate_docx_report,
    generate_html_report,
    generate_odt_report,
    generate_pdf_report,
    generate_sheet_report,
)
from app.services.requirement_state import live_requirement

router = APIRouter(prefix="/api/v1/projects/{project_id}/reports", tags=["reports"])


def _collect_rows(db: Session, project_id: UUID, payload: ReportRequest, user_id: UUID) -> list[ReportRequirementRow]:
    """Collects requirement rows for a report, applying R-G-03 filters. Columns modules add to the requirement list
    (`services.record_extensions`) are included for what `user_id` may see.

    The ID is shown as the project's own report rule says (bare, or qualified by the project code when the
    organisation enforces it); the viewer's preference is not applied, so a saved report reads the same for everyone.
    """
    project = project_or_404(db, project_id)
    enforced = get_or_404(db, Organization, project.organization_id, "Organisation").enforce_code_everywhere
    components = {c.id: c for c in db.scalars(select(ProjectComponent).where(ProjectComponent.project_id == project_id)).all()}
    categories = {c.id: c for c in db.scalars(select(ProjectCategory).where(ProjectCategory.project_id == project_id)).all()}
    query = select(Requirement).where(Requirement.project_id == project_id)
    if not payload.include_ended:
        query = query.where(live_requirement())
    requirements = db.scalars(query).all()  # query-order-ok: the rows are sorted by code below
    # The current versions and tags of every requirement are read in one statement each, not one per row.
    ids = [req.id for req in requirements]
    versions = {v.requirement_id: v for v in db.scalars(select(RequirementVersion).where(
        RequirementVersion.requirement_id.in_(ids), RequirementVersion.valid_to.is_(None)))} if ids else {}
    tags_by_id = tag_service.keywords_for_requirements(db, ids) if ids else {}
    places = requirement_places(db, ids)
    link_columns, link_values = record_extensions.contributed_values(db, project, "requirement", ids, user_id)

    rows = []
    for req in requirements:
        version = versions.get(req.id)
        if version is None:
            raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Requirement has no current version.")
        if payload.status is not None and version.status != payload.status:
            continue
        keywords = tags_by_id.get(req.id, [])
        if payload.keyword is not None and payload.keyword.casefold() not in {k.casefold() for k in keywords}:
            continue
        own_code = display_code(req.unique_code, project.code, own_project_code=project.code, enforced=enforced)
        # The requirement is listed under each place it sits in, named by that place's own code; the filters narrow
        # the places, so a component filter lists it under that component's code.
        for place in places.get(req.id, [])[: 1 if payload.primary_places_only else None]:
            if payload.component_id is not None and place.pair.component_id != payload.component_id:
                continue
            if payload.category_id is not None and place.pair.category_id != payload.category_id:
                continue
            component = components.get(place.pair.component_id)
            category = categories.get(place.pair.category_id) if place.pair.category_id else None
            rows.append(ReportRequirementRow(
                unique_code=display_code(place.code, project.code, own_project_code=project.code, enforced=enforced),
                tags=", ".join(keywords) if keywords else "", name=version.name, reasoning=version.reasoning,
                clarification=version.clarification, status=version.status.value,
                component_name=component.name if component else "",
                category_name=category.name if category else "",
                component_sort_order=component.sort_order if component else 0,
                category_sort_order=category.sort_order if category else 0,
                same_as=own_code if place.alias_id is not None else "",
                links=tuple(
                    (column.label, record_extensions.cell_text(link_values.get(req.id, {}).get(column.key)))
                    for column in link_columns
                ),
            ))
    rows.sort(key=lambda r: natural_key(r.unique_code))  # code order: this report has no ReportContext
    return rows


def _resource_sections_markdown(db: Session, project: Project, resource_file_ids: list[UUID]) -> str:
    """Renders selected org shared resource files as additional Markdown
    report sections (R-G-04). Only text/markdown content can be rendered
    as text; other content types are noted but not embedded."""
    if not resource_file_ids:
        return ""
    sections = []
    for file_id in resource_file_ids:
        asset = db.get(FileAsset, file_id)
        if asset is None or asset.organization_id != project.organization_id or not asset.is_org_resource:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{file_id} is not a shared resource in this organisation.")
        sections.append(f"# {asset.filename}\n")
        if asset.content_type.startswith("text/"):
            sections.append(read_file(asset).decode("utf-8", errors="replace"))
        else:
            sections.append(f"*(binary file '{asset.filename}', not rendered inline)*")
    return "\n\n".join(sections)


@router.post("")
def generate_report(
    project_id: UUID, payload: ReportRequest,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """Generates a requirements report in `payload.format` — PDF (R-F-01),
    DOCX, ODT, HTML, or the flat table as CSV, XLSX or ODS (R-F-02). Requirement collection/filtering (R-G-03) is
    identical for every format; only CSV's branching below is genuinely
    format-specific (no branding/markdown/chapters concept for a flat
    export). The document formats are rendered from the same neutral document
    (`services.report_model`).

    The selected resource files (R-G-04) follow the requirement tables. An
    introduction, chapters or appendices belong to a report layout, not here."""
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    heavy_work.begin(project.organization_id, "report")
    rows = _collect_rows(db, project_id, payload, current_user.id)
    log_event(
        db, entity_type="project", entity_id=project_id, action="requirements_report_generated", actor_id=current_user.id,
        organization_id=project.organization_id, project_id=project_id, detail={"format": payload.format, "rows": len(rows)},
    )
    db.commit()

    org = db.get(Organization, project.organization_id)
    stem = org_default_stem(
        org, project, title="Requirements report", extension=payload.format,
        fallback=f"{filename_safe(project.name, fallback='project')}-requirements",
    )
    if payload.format == "csv":
        return file_response(generate_csv_report(rows, terminology=project.terminology), stem, "csv")
    if payload.format in ("xlsx", "ods"):
        return file_response(
            generate_sheet_report(payload.format, rows, project.name, terminology=project.terminology), stem, payload.format,
        )

    resource_markdown = _resource_sections_markdown(db, project, payload.resource_file_ids)

    assert org is not None  # the project's own organisation
    branding = resolve_branding(db, org)

    # Precedence: an explicit per-generation choice wins, else the organisation's setting.
    chapters_per_component = (
        payload.chapters_per_component if payload.chapters_per_component is not None else org.report_chapters_per_component
    )

    images = resolve_report_images(db, project.organization_id, resource_markdown)
    generate = {
        "pdf": generate_pdf_report, "docx": generate_docx_report, "odt": generate_odt_report, "html": generate_html_report,
    }[payload.format]
    document_bytes = generate(
        project_name=project.name, rows=rows, post_markdown=resource_markdown,
        branding=branding, images=images, chapters_per_component=chapters_per_component,
    )
    return file_response(document_bytes, stem, payload.format)
