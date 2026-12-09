"""
Module: modules.workflow_capture.drawing_routes

The endpoints of a BPMN diagram's drawing, registered on both routers by `add_drawing_routes`: reading and saving the
document, importing one as a new diagram, converting a written diagram, and downloading a diagram (a BPMN diagram as
BPMN or SVG, a service blueprint as SVG).

RBAC: reading and downloading need what reading the workflow needs; saving needs the right to manage workflows, and the
right to manage steps when a step changes; importing and converting need both.

Design decisions:
- The document travels in request and response bodies only, never in a URL, a log or an audit event.
- A download is audited as an export (`records_exported`) with the record type and format, committed before the file is
  returned, and shows the same content the page shows the caller (the version still served during a revision). A service
  blueprint's file names only the Pain Points the person downloading may view.
- An SVG writes the lanes as the workflow's lane label setting says, with the actors the person downloading may view,
  and a person's name only where the personal-data policy allows it (`actors.drawing_labels`). A BPMN file never holds
  actors.

Dependencies: `actors`, `record_routes`, `bpmn_save`, `bpmn_svg`, `blueprint_svg`, `blueprint_markers`, `views`;
core `services.audit`, `services.downloads`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.modules.workflow_capture import actors, blueprint_markers, bpmn_save, records, views
from app.modules.workflow_capture._shared import require_author
from app.modules.workflow_capture.blueprint_svg import render_blueprint
from app.modules.workflow_capture.bpmn_svg import render_drawing
from app.modules.workflow_capture.bpmn_xml import BpmnDocument, BpmnError
from app.modules.workflow_capture.constants import (
    STEP_MANAGE_PERMISSION,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_MANAGE_PERMISSION,
)
from app.modules.workflow_capture.enums import DiagramKind
from app.modules.workflow_capture.record_routes import Context, as_http
from app.modules.workflow_capture.schemas import DrawingConvert, DrawingImport, DrawingOut, DrawingSave
from app.services.audit import log_event
from app.services.downloads import content_disposition

_MEDIA = {"bpmn": "application/xml", "svg": "image/svg+xml"}


def add_drawing_routes(router: APIRouter, context: Callable[..., Context]) -> None:
    """Adds the drawing routes, finding the owner through `context`."""
    base = "/workflows/{workflow_id}/diagrams/{diagram_id}"

    def authors(db: Session, ctx: Context) -> None:
        require_author(db, ctx.user, ctx.owner, WORKFLOW_MANAGE_PERMISSION)
        require_author(db, ctx.user, ctx.owner, STEP_MANAGE_PERMISSION)

    def drawing(
        db: Session, ctx: Context, workflow_id: uuid.UUID, diagram_id: uuid.UUID, view: views.View | None,
    ) -> DrawingOut:
        workflow = as_http(lambda: records.read_workflow(db, ctx.owner, workflow_id))
        return as_http(lambda: views.drawing_view(db, ctx.user, ctx.owner, workflow, diagram_id, view))

    @router.get(base + "/bpmn", response_model=DrawingOut)
    def get_drawing(
        workflow_id: uuid.UUID, diagram_id: uuid.UUID, view: views.View | None = None, ctx: Context = Depends(context),
        db: Session = Depends(get_db),
    ):
        """A BPMN diagram with its BPMN 2.0 document. `view` chooses as it does for the workflow."""
        return drawing(db, ctx, workflow_id, diagram_id, view)

    @router.put(base + "/bpmn", response_model=DrawingOut)
    def save_drawing(
        workflow_id: uuid.UUID, diagram_id: uuid.UUID, payload: DrawingSave, ctx: Context = Depends(context),
        db: Session = Depends(get_db),
    ):
        """Stores a BPMN diagram's document; its lanes, steps and connections are made to match. The body quotes the
        diagram's `row_version` (409 if stale). 409 while a step that has links or comments is no longer drawn and
        `linked_steps` is not given. Changing any step also needs the right to manage steps."""
        require_author(db, ctx.user, ctx.owner, WORKFLOW_MANAGE_PERMISSION)
        as_http(lambda: bpmn_save.save_drawing(
            db, ctx.owner, ctx.user, workflow_id, diagram_id, payload,
            require_step_author=lambda: require_author(db, ctx.user, ctx.owner, STEP_MANAGE_PERMISSION),
        ))
        db.commit()
        return drawing(db, ctx, workflow_id, diagram_id, "draft")

    @router.post(base + "/convert", response_model=DrawingOut)
    def convert_diagram(
        workflow_id: uuid.UUID, diagram_id: uuid.UUID, payload: DrawingConvert, ctx: Context = Depends(context),
        db: Session = Depends(get_db),
    ):
        """Makes a written diagram a BPMN diagram with the given drawing. A version is kept first. 400 for a diagram of
        another kind; 409 for a stale `row_version`."""
        authors(db, ctx)
        as_http(lambda: bpmn_save.convert_diagram(db, ctx.owner, ctx.user, workflow_id, diagram_id, payload))
        db.commit()
        return drawing(db, ctx, workflow_id, diagram_id, "draft")

    @router.post(
        "/workflows/{workflow_id}/diagrams/import", response_model=DrawingOut, status_code=status.HTTP_201_CREATED,
    )
    def import_diagram(
        workflow_id: uuid.UUID, payload: DrawingImport, ctx: Context = Depends(context), db: Session = Depends(get_db),
    ):
        """Adds a BPMN diagram from a BPMN 2.0 document. `warnings` says what it could not carry over."""
        authors(db, ctx)
        diagram_id, warnings = as_http(lambda: bpmn_save.import_diagram(
            db, ctx.owner, ctx.user, workflow_id, payload.name, payload.xml,
        ))
        db.commit()
        found = drawing(db, ctx, workflow_id, diagram_id, "draft")
        return found.model_copy(update={"warnings": warnings})

    def picture_of(
        db: Session, ctx: Context, workflow_id: uuid.UUID, diagram_id: uuid.UUID, view: views.View | None,
        file_format: str,
    ) -> tuple[str, str, actors.FileLabels | None]:
        """`(diagram name, file content, lane words)` of a download; a BPMN file holds the lane names only.

        Raises:
            HTTPException: 404 for a diagram the content does not hold; 400 for a format its kind does not have.
        """
        workflow = as_http(lambda: records.read_workflow(db, ctx.owner, workflow_id))
        found, _ = as_http(lambda: views.diagram_view(db, ctx.user, ctx.owner, workflow, diagram_id, view))
        if found.kind == DiagramKind.SERVICE_BLUEPRINT.value:
            if file_format != "svg":
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "A service blueprint downloads as SVG only.")
            markers = blueprint_markers.markers_of(db, ctx.user, ctx.owner, [step.id for step in found.steps])
            words = blueprint_markers.marker_words(db, ctx.owner, markers)
            labels = actors.drawing_labels(db, ctx.user, ctx.owner, found)
            content = found.model_dump(mode="json")
            for lane, shown in zip(found.lanes, content["lanes"], strict=True):
                shown["name"] = labels.by_lane[lane.id]
            return found.name, render_blueprint(content, words), labels
        document = drawing(db, ctx, workflow_id, diagram_id, view).xml
        if file_format != "svg":
            return found.name, document, None
        labels = actors.drawing_labels(db, ctx.user, ctx.owner, found)
        by_element = {
            lane.diagram_element_id: labels.by_lane[lane.id]
            for lane in found.lanes
            if lane.diagram_element_id and labels.by_lane[lane.id] != lane.name
        }
        try:
            return found.name, render_drawing(BpmnDocument.from_text(document), by_element), labels
        except BpmnError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    @router.get(base + "/file")
    def download_diagram(
        workflow_id: uuid.UUID, diagram_id: uuid.UUID, file_format: Literal["bpmn", "svg"] = Query("bpmn", alias="format"),
        view: views.View | None = None, ctx: Context = Depends(context), db: Session = Depends(get_db),
    ):
        """A BPMN diagram as a BPMN 2.0 file or an SVG picture, or a service blueprint as an SVG picture. The download is
        audited as an export."""
        name, content, labels = picture_of(db, ctx, workflow_id, diagram_id, view, file_format)
        log_event(
            db, action="records_exported", actor_id=ctx.user.id,
            entity_type="project" if ctx.owner.project is not None else "organization",
            entity_id=ctx.owner.project_id or ctx.owner.organization_id,
            organization_id=ctx.owner.organization_id, project_id=ctx.owner.project_id,
            detail={
                "record_type": WORKFLOW_ARTEFACT_TYPE, "format": file_format, "rows": 1, "columns": 0, "filters": [],
                "omitted_sensitivity": labels.omitted if labels else [],
                "included_sensitivity": labels.included if labels else [], "diagram_id": str(diagram_id),
            },
        )
        db.commit()
        return Response(
            content=content.encode("utf-8"), media_type=_MEDIA[file_format],
            headers={
                "Content-Disposition": content_disposition("attachment", f"{name}.{file_format}"),
                "X-Content-Type-Options": "nosniff",
            },
        )
