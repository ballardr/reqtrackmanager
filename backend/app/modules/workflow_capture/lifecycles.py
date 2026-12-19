"""
Module: modules.workflow_capture.lifecycles

The state path of a workflow as a `LifecycleDefinition`: Draft, Under review, Approved, with Archived off the path.

Responsibilities:
- Declare every move the type can make (`TRANSITIONS`), Under review optional and Approved gated.
- Check, for a move into a state, that the person may enter it (`_entry_guard`).

Design decisions:
- Approved is always gated: only an approver moves a workflow into it, and the platform's approval separation setting
  decides whether its creator may. Under review is the one optional state, turned on or off by the shared lifecycle
  settings as for Decisions, so turning it off leaves Draft to Approved with the approval kept.
- Approved to Draft is the move *Start revision* makes (`transitions.start_revision`); the served version is kept.
- An organisation's own workflows have no project to configure, so they keep the full path through Under review.

Dependencies: `approval`, `_shared`.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.registry import STATE_KIND_APPROVED, LifecycleDefinition
from app.modules.workflow_capture.constants import WORKFLOW_ARTEFACT_TYPE, WORKFLOW_MANAGE_PERMISSION
from app.modules.workflow_capture.enums import WORKFLOW_STATUS_LABEL, WorkflowStatus
from app.modules.workflow_capture.models import Workflow

_DRAFT = WorkflowStatus.DRAFT.value
_IN_REVIEW = WorkflowStatus.IN_REVIEW.value
_APPROVED = WorkflowStatus.APPROVED.value
_ARCHIVED = WorkflowStatus.ARCHIVED.value

TRANSITIONS: dict[str, frozenset[str]] = {
    _DRAFT: frozenset({_IN_REVIEW, _ARCHIVED}),
    _IN_REVIEW: frozenset({_APPROVED, _DRAFT, _ARCHIVED}),
    _APPROVED: frozenset({_DRAFT, _ARCHIVED}),
    _ARCHIVED: frozenset({_DRAFT}),
}


def _entry_guard(db: Session, user: User, project: Project, record_id: uuid.UUID, state: str) -> None:
    """Refuses (403) when `user` may not move the workflow into `state`: an approver approves, otherwise an author makes
    the move.

    Raises:
        HTTPException: 403.
    """
    from app.modules.workflow_capture import approval
    from app.modules.workflow_capture._shared import RecordOwner, require_author

    owner = RecordOwner.of_project(project)
    if state == _APPROVED:
        approval.require_approver(db, user, owner, db.get(Workflow, record_id))
    else:
        require_author(db, user, owner, WORKFLOW_MANAGE_PERMISSION)


LIFECYCLES: dict[str, LifecycleDefinition] = {
    WORKFLOW_ARTEFACT_TYPE: LifecycleDefinition(
        label="Workflow", path=(_DRAFT, _IN_REVIEW, _APPROVED), transitions=TRANSITIONS, labels=WORKFLOW_STATUS_LABEL,
        optional=(_IN_REVIEW,), gated=(_APPROVED,), entry_guard=_entry_guard, record_model=Workflow,
        state_kinds={_APPROVED: STATE_KIND_APPROVED},
    ),
}
