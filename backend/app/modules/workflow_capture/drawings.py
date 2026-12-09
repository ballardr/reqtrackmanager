"""
Module: modules.workflow_capture.drawings

A diagram as a server-drawn SVG picture, for a download and for a report.

Responsibilities:
- `svg_of`: the SVG of one BPMN diagram or service blueprint with the words its lanes carry, and what the words hold.

Design decisions:
- One function serves the download route and the reports, so a file and a report show the same picture of the same
  content (`views.diagram_view`).
- Lanes are written as the workflow's *Lane labels* setting says unless the caller overrides it, with the actors the
  reader may view; a person's name appears only where the personal-data policy allows it (`actors.drawing_labels`).
- A service blueprint's markers name only the Pain Points the reader may view.

Dependencies: `actors`, `blueprint_markers`, `blueprint_svg`, `bpmn_svg`, `bpmn_xml`, `views`.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.user import User
from app.modules.workflow_capture import actors, blueprint_markers, views
from app.modules.workflow_capture._shared import RecordOwner
from app.modules.workflow_capture.blueprint_svg import render_blueprint
from app.modules.workflow_capture.bpmn_svg import render_drawing
from app.modules.workflow_capture.bpmn_xml import BpmnDocument, BpmnError
from app.modules.workflow_capture.enums import DiagramKind
from app.modules.workflow_capture.errors import RuleError
from app.modules.workflow_capture.models import Workflow
from app.modules.workflow_capture.schemas import DiagramOut


def svg_of(
    db: Session, user: User, owner: RecordOwner, workflow: Workflow, diagram_id: uuid.UUID,
    view: views.View | None = None, lane_label: str | None = None,
) -> tuple[DiagramOut, str, actors.FileLabels]:
    """One diagram of a workflow drawn as SVG.

    Args:
        db: Database session.
        user: The reader; what they may view decides the actors and markers named.
        owner: Whose page is being read.
        workflow: The workflow holding the diagram.
        diagram_id: The diagram to draw.
        view: Which content to draw while a revision is pending (see `views.diagram_view`).
        lane_label: A `LaneLabel` value that replaces the workflow's own setting, or `None`.

    Returns:
        The diagram as the reader sees it, its SVG, and the words written on its lanes.

    Raises:
        RuleError: 404 for a diagram the content does not hold; 400 for a written diagram, which has no drawing, or a
            BPMN document that cannot be drawn.
    """
    found, _ = views.diagram_view(db, user, owner, workflow, diagram_id, view)
    if lane_label is not None:
        found.lane_label = lane_label
    if found.kind == DiagramKind.WRITTEN.value:
        raise RuleError("Only a BPMN diagram has a drawing.", 400)
    labels = actors.drawing_labels(db, user, owner, found)
    if found.kind == DiagramKind.SERVICE_BLUEPRINT.value:
        markers = blueprint_markers.markers_of(db, user, owner, [step.id for step in found.steps])
        words = blueprint_markers.marker_words(db, owner, markers)
        content = found.model_dump(mode="json")
        for lane, shown in zip(found.lanes, content["lanes"], strict=True):
            shown["name"] = labels.by_lane[lane.id]
        return found, render_blueprint(content, words), labels
    document = views.drawing_view(db, user, owner, workflow, diagram_id, view).xml
    by_element = {
        lane.diagram_element_id: labels.by_lane[lane.id]
        for lane in found.lanes
        if lane.diagram_element_id and labels.by_lane[lane.id] != lane.name
    }
    try:
        return found, render_drawing(BpmnDocument.from_text(document), by_element), labels
    except BpmnError as exc:
        raise RuleError(str(exc), 400) from exc
