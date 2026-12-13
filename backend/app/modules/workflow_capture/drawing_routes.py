"""
Module: modules.workflow_capture.drawing_routes

The endpoints that draw and exchange a workflow's views, registered on both routers by `add_drawing_routes`: downloading
the BPMN view (as a BPMN 2.0 file or an SVG picture) and the Blueprint view (as an SVG picture), reading the Blueprint
view's Pain Point markers for the page, and importing a BPMN file as a new draft workflow (a preview, then the import).

RBAC: downloading and reading the markers need what reading the workflow needs; importing and previewing need the right to manage workflows and
steps.

Design decisions:
- The file travels in request and response bodies only, never in a URL, a log or an audit event.
- A download is audited as an export (`records_exported`) with the record type and format, committed before the file is
  returned, and shows the same content the page shows the caller (the version still served during a revision).
- An SVG writes the lanes as the workflow's lane label setting says, with the actors the person downloading may view,
  and a person's name only where the personal-data policy allows it (`actors.drawing_labels`). A BPMN file never holds
  actors.
- Importing makes a new draft workflow of the owner the request is made from; the preview writes nothing.

Dependencies: `actors`, `bpmn_import`, `drawings`, `record_routes`, `records`, `views`;
core `services.audit`, `services.downloads`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.modules.workflow_capture import actors, bpmn_import, drawings, records, views
from app.modules.workflow_capture._shared import require_author
from app.modules.workflow_capture.constants import (
    STEP_MANAGE_PERMISSION,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_MANAGE_PERMISSION,
)
from app.modules.workflow_capture.enums import LaneLabel, ViewKind
from app.modules.workflow_capture.record_routes import Context, as_http
from app.modules.workflow_capture.schemas import BpmnImportPreview, BpmnImportRequest, MarkerOut, WorkflowDetailOut
from app.services.audit import log_event
from app.services.downloads import content_disposition

_MEDIA = {"bpmn": "application/xml", "svg": "image/svg+xml"}


def add_drawing_routes(router: APIRouter, context: Callable[..., Context]) -> None:
    """Adds the view download and BPMN import routes, finding the owner through `context`."""

    def authors(db: Session, ctx: Context) -> None:
        require_author(db, ctx.user, ctx.owner, WORKFLOW_MANAGE_PERMISSION)
        require_author(db, ctx.user, ctx.owner, STEP_MANAGE_PERMISSION)

    @router.post("/workflows/import-bpmn/preview", response_model=BpmnImportPreview)
    def preview_bpmn_import(payload: BpmnImportRequest, ctx: Context = Depends(context), db: Session = Depends(get_db)):
        """What importing a BPMN 2.0 file would create and leave out. Writes nothing. 400 for a file that cannot be read."""
        authors(db, ctx)
        return as_http(lambda: bpmn_import.plan(payload.xml, payload.title).preview)

    @router.post("/workflows/import-bpmn", response_model=WorkflowDetailOut, status_code=status.HTTP_201_CREATED)
    def import_bpmn(payload: BpmnImportRequest, ctx: Context = Depends(context), db: Session = Depends(get_db)):
        """Makes a new draft workflow from a BPMN 2.0 file: its pools, lanes, steps and connections. What a workflow has no
        field for is left out; `preview_bpmn_import` says what."""
        workflow, _ = as_http(lambda: bpmn_import.apply(db, ctx.owner, ctx.user, payload.xml, payload.title))
        db.commit()
        db.refresh(workflow)
        return views.workflow_detail(db, ctx.user, ctx.owner, workflow)

    def audited(db: Session, ctx: Context, workflow_id: uuid.UUID, file_format: str, labels: actors.FileLabels | None) -> None:
        log_event(
            db, action="records_exported", actor_id=ctx.user.id,
            entity_type="project" if ctx.owner.project is not None else "organization",
            entity_id=ctx.owner.project_id or ctx.owner.organization_id,
            organization_id=ctx.owner.organization_id, project_id=ctx.owner.project_id,
            detail={
                "record_type": WORKFLOW_ARTEFACT_TYPE, "format": file_format, "rows": 1, "columns": 0, "filters": [],
                "omitted_sensitivity": labels.omitted if labels else [],
                "included_sensitivity": labels.included if labels else [], "workflow_id": str(workflow_id),
            },
        )
        db.commit()

    def download(
        content: str, name: str, file_format: str,
    ) -> Response:
        return Response(
            content=content.encode("utf-8"), media_type=_MEDIA[file_format],
            headers={
                "Content-Disposition": content_disposition("attachment", f"{name}.{file_format}"),
                "X-Content-Type-Options": "nosniff",
            },
        )

    @router.get("/workflows/{workflow_id}/views/bpmn")
    def download_bpmn_view(
        workflow_id: uuid.UUID, file_format: Literal["bpmn", "svg"] = Query("bpmn", alias="format"),
        view: views.View | None = None, lane_labels: LaneLabel | None = None, version_id: uuid.UUID | None = None,
        ctx: Context = Depends(context), db: Session = Depends(get_db),
    ):
        """The BPMN view as a BPMN 2.0 file or an SVG picture. `view` chooses the content as it does for the workflow, or
        `version_id` a kept version of one of the owner's workflows; `lane_labels` replaces the workflow's lane label
        setting in a picture. 400 when the workflow hides the view. The download is audited as an export."""
        workflow = as_http(lambda: records.read_workflow(db, ctx.owner, workflow_id))
        if file_format == "bpmn":
            text = as_http(lambda: drawings.bpmn_file_of(db, ctx.user, ctx.owner, workflow, view, version_id))
            audited(db, ctx, workflow_id, file_format, None)
            return download(text, f"{workflow.title} BPMN", file_format)
        picture = as_http(lambda: drawings.picture_of(
            db, ctx.user, ctx.owner, workflow, ViewKind.BPMN, view, lane_labels.value if lane_labels else None, version_id,
        ))
        audited(db, ctx, workflow_id, file_format, picture.labels)
        return download(picture.svg, f"{workflow.title} BPMN", file_format)

    @router.get("/workflows/{workflow_id}/markers", response_model=list[MarkerOut])
    def get_blueprint_markers(
        workflow_id: uuid.UUID, view: views.View | None = None, version_id: uuid.UUID | None = None,
        ctx: Context = Depends(context), db: Session = Depends(get_db),
    ):
        """What marks each step on the Blueprint view: the Pain Points linked to it that the caller may view, and its tags.
        Only steps that have a marker are listed. 400 when the workflow hides the Blueprint view."""
        workflow = as_http(lambda: records.read_workflow(db, ctx.owner, workflow_id))
        return as_http(lambda: drawings.blueprint_markers_of(db, ctx.user, ctx.owner, workflow, view, version_id))

    @router.get("/workflows/{workflow_id}/views/blueprint")
    def download_blueprint_view(
        workflow_id: uuid.UUID, view: views.View | None = None, lane_labels: LaneLabel | None = None,
        version_id: uuid.UUID | None = None, ctx: Context = Depends(context), db: Session = Depends(get_db),
    ):
        """The Blueprint view as an SVG picture, its markers naming only the Pain Points the person downloading may view.
        400 when the workflow hides the view. The download is audited as an export."""
        workflow = as_http(lambda: records.read_workflow(db, ctx.owner, workflow_id))
        picture = as_http(lambda: drawings.picture_of(
            db, ctx.user, ctx.owner, workflow, ViewKind.BLUEPRINT, view, lane_labels.value if lane_labels else None,
            version_id,
        ))
        audited(db, ctx, workflow_id, "svg", picture.labels)
        return download(picture.svg, f"{workflow.title} Blueprint", "svg")
