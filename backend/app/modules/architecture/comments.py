"""
Module: modules.architecture.comments

Opts the architecture types (a state takes none: its comments are its diagram's) into the generic record comments
(`services.record_comments`), whose routes (`routers.record_comments`) serve every type.

Responsibilities:
- `RECORD_COMMENTS`: the `RecordCommentProvider` of each type. A diagram's threads may be pinned to a free spot, a box
  (an element placed on it) or a line (a connection of its project); a state machine diagram's, to a state or a
  transition of it; an element or connection takes ordinary comments only.

Design decisions:
- A `node` key is an element id and an `edge` key a connection id, never a canvas-local id: a drawn line may be a
  rolled-up or bridged one, and the browser anchors a comment to one of its underlying connections, so the key stays
  true when the drawing changes.

External dependencies: `services.record_comments`, `modules.registry`.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.architecture.models import (
    ArchitectureConnection,
    ArchitectureDiagramPlacement,
    ArchitectureState,
    ArchitectureTransition,
)
from app.modules.architecture.service import (
    CONNECTION_ARTEFACT_TYPE,
    DIAGRAM_ARTEFACT_TYPE,
    ELEMENT_ARTEFACT_TYPE,
    STATE_MACHINE_ARTEFACT_TYPE,
)
from app.modules.registry import RecordCommentProvider


def _as_uuid(key: str) -> uuid.UUID | None:
    """The key as a UUID, or `None` when it is not one."""
    try:
        return uuid.UUID(key)
    except ValueError:
        return None


def validate_diagram_anchor(db: Session, project_id: uuid.UUID, diagram_id: uuid.UUID, kind: str, key: str) -> bool:
    """Whether a diagram's pin may anchor to `key`: an element placed on the diagram (`node`) or a connection of the
    diagram's project (`edge`)."""
    target = _as_uuid(key)
    if target is None:
        return False
    if kind == "node":
        return db.scalar(
            select(ArchitectureDiagramPlacement.id).where(
                ArchitectureDiagramPlacement.diagram_id == diagram_id, ArchitectureDiagramPlacement.element_id == target
            )
        ) is not None
    if kind == "edge":
        return db.scalar(
            select(ArchitectureConnection.id).where(
                ArchitectureConnection.id == target, ArchitectureConnection.project_id == project_id
            )
        ) is not None
    return False


def validate_state_machine_anchor(
    db: Session, project_id: uuid.UUID, diagram_id: uuid.UUID, kind: str, key: str,
) -> bool:
    """Whether a state machine diagram's pin may anchor to `key`: a state of the diagram (`node`) or one of its
    transitions (`edge`)."""
    target = _as_uuid(key)
    if target is None:
        return False
    if kind == "node":
        return db.scalar(
            select(ArchitectureState.id).where(
                ArchitectureState.id == target, ArchitectureState.state_machine_diagram_id == diagram_id,
                ArchitectureState.project_id == project_id,
            )
        ) is not None
    if kind == "edge":
        return db.scalar(
            select(ArchitectureTransition.id).where(
                ArchitectureTransition.id == target, ArchitectureTransition.state_machine_diagram_id == diagram_id
            )
        ) is not None
    return False


RECORD_COMMENTS: dict[str, RecordCommentProvider] = {
    ELEMENT_ARTEFACT_TYPE: RecordCommentProvider(),
    CONNECTION_ARTEFACT_TYPE: RecordCommentProvider(),
    DIAGRAM_ARTEFACT_TYPE: RecordCommentProvider(
        anchor_kinds=("node", "edge"), validate_anchor=validate_diagram_anchor
    ),
    STATE_MACHINE_ARTEFACT_TYPE: RecordCommentProvider(
        anchor_kinds=("node", "edge"), validate_anchor=validate_state_machine_anchor
    ),
}
