"""
Module: modules.workflow_capture.drawings

A workflow's views as server-drawn pictures and files, for a download and for a report.

Responsibilities:
- `picture_of`: the SVG of the BPMN view or the Blueprint view of what a reader is shown, with the words its lanes carry.
- `bpmn_file_of`: the BPMN 2.0 file of the same content.

Design decisions:
- One function serves the download routes and the reports, so a file and a report show the same picture of the same
  content (`views.content_in_view`, the version still served during a revision included).
- Lanes are written as the workflow's *Lane labels* setting says unless the caller overrides it, with the actors the
  reader may view; a person's name appears only where the personal-data policy allows it (`actors.drawing_labels`). A BPMN
  file never holds actors.
- A view the workflow hides has no picture and no file.
- A service blueprint's markers name only the Pain Points the reader may view.

Dependencies: `actors`, `blueprint_layout`, `blueprint_markers`, `blueprint_svg`, `bpmn_export`, `bpmn_svg`,
`drawing_content`, `layout_bpmn`, `views`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models.user import User
from app.modules.workflow_capture import (
    actors,
    blueprint_markers,
    bpmn_export,
    drawing_content,
    layout_bpmn,
    views,
)
from app.modules.workflow_capture._shared import RecordOwner
from app.modules.workflow_capture.blueprint_svg import render_blueprint
from app.modules.workflow_capture.bpmn_svg import render_drawing
from app.modules.workflow_capture.enums import ViewKind
from app.modules.workflow_capture.errors import RuleError
from app.modules.workflow_capture.models import Workflow
from app.modules.workflow_capture.schemas import ContentOut, MarkerOut


@dataclass(frozen=True)
class Picture:
    """A drawn view.

    Attributes:
        svg: The SVG document.
        labels: The words written on the lanes, and what they hold.
    """

    svg: str
    labels: actors.FileLabels


def _shown(
    db: Session, user: User, owner: RecordOwner, workflow: Workflow, view: ViewKind, version_view: views.View | None,
    version_id: uuid.UUID | None = None,
) -> ContentOut:
    """The content a reader is shown, with actors filled in: a kept version when `version_id` names one.

    Raises:
        RuleError: 400 when the workflow hides `view`; 404 for a version the owner's workflow does not have.
    """
    if version_id is not None:
        content = views.content_of_version(db, owner, workflow, version_id)
    else:
        content, _ = views.content_in_view(db, user, owner, workflow, version_view)
    if view.value in content.hidden_views:
        raise RuleError("This view is hidden for the workflow.", 400)
    actors.fill(db, user, owner, [content])
    return content


def picture_of(
    db: Session, user: User, owner: RecordOwner, workflow: Workflow, view: ViewKind,
    version_view: views.View | None = None, lane_label: str | None = None, version_id: uuid.UUID | None = None,
) -> Picture:
    """The SVG picture of one view of a workflow.

    Args:
        db: Database session.
        user: The reader; what they may view decides the actors and markers named.
        owner: Whose page is being read.
        workflow: The workflow to draw.
        view: `bpmn` or `blueprint`; the written outline has no picture.
        version_view: Which content to draw while a revision is pending (see `views.workflow_detail`).
        lane_label: A `LaneLabel` value that replaces the workflow's own setting, or `None`.
        version_id: A kept version to draw instead of the content `version_view` chooses.

    Raises:
        RuleError: 400 for the outline, which has no picture, or a hidden view.
    """
    if view == ViewKind.OUTLINE:
        raise RuleError("Only the BPMN and Blueprint views have a picture.", 400)
    content = _shown(db, user, owner, workflow, view, version_view, version_id)
    if lane_label is not None:
        content.lane_label = lane_label
    labels = actors.drawing_labels(db, user, owner, content)
    if view == ViewKind.BLUEPRINT:
        top = [s.id for s in content.steps if s.parent_step_id is None]
        markers = blueprint_markers.markers_of(db, user, owner, top)
        words = blueprint_markers.marker_words(db, owner, markers)
        given = drawing_content.blueprint_content(content, labels.by_lane)
        return Picture(render_blueprint(given, words), labels)
    laid = layout_bpmn.layout(drawing_content.bpmn_content(content, labels.by_lane))
    return Picture(render_drawing(laid), labels)


def blueprint_markers_of(
    db: Session, user: User, owner: RecordOwner, workflow: Workflow, version_view: views.View | None = None,
    version_id: uuid.UUID | None = None,
) -> list[MarkerOut]:
    """What marks each top-level step of the Blueprint view for this reader: its Pain Points they may view and its tags.

    Raises:
        RuleError: 400 when the workflow hides the Blueprint view.
    """
    content = _shown(db, user, owner, workflow, ViewKind.BLUEPRINT, version_view, version_id)
    return blueprint_markers.markers_of(db, user, owner, [s.id for s in content.steps if s.parent_step_id is None])


def bpmn_file_of(
    db: Session, user: User, owner: RecordOwner, workflow: Workflow, version_view: views.View | None = None,
    version_id: uuid.UUID | None = None,
) -> str:
    """The BPMN 2.0 file of a workflow, with pool and lane names and never an actor.

    Raises:
        RuleError: 400 when the workflow hides the BPMN view; 404 for a version the workflow does not have.
    """
    content = _shown(db, user, owner, workflow, ViewKind.BPMN, version_view, version_id)
    return bpmn_export.export_bpmn(content, workflow.title)
