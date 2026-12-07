"""
Module: modules.workflow_capture.lifecycles

The state path of a workflow as a `LifecycleDefinition`: Draft, In review, Active, with Archived off the path.

Responsibilities:
- Declare every move the type can make (`TRANSITIONS`) and the ones open under the approval setting (`moves`).
- Declare Active gated, so the approval separation and approval policy settings cover workflows.
- Check, for a move into a state, that the person may enter it (`_entry_guard`).

Design decisions:
- No state is optional: whether In review is used is the module's approval setting (`approval`), not a project's
  lifecycle choice, because turning the step off would remove an approval.
- With approval required a draft goes to In review and an approver activates it; without it a draft is activated
  directly. A workflow already in review when the setting changes can still be activated or returned.

Dependencies: `approval`, `_shared`.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.registry import LifecycleDefinition
from app.modules.workflow_capture.constants import WORKFLOW_ARTEFACT_TYPE, WORKFLOW_MANAGE_PERMISSION
from app.modules.workflow_capture.enums import WORKFLOW_STATUS_LABEL, WorkflowStatus
from app.modules.workflow_capture.models import Workflow

_DRAFT = WorkflowStatus.DRAFT.value
_IN_REVIEW = WorkflowStatus.IN_REVIEW.value
_ACTIVE = WorkflowStatus.ACTIVE.value
_ARCHIVED = WorkflowStatus.ARCHIVED.value

TRANSITIONS: dict[str, frozenset[str]] = {
    _DRAFT: frozenset({_IN_REVIEW, _ACTIVE, _ARCHIVED}),
    _IN_REVIEW: frozenset({_ACTIVE, _DRAFT, _ARCHIVED}),
    _ACTIVE: frozenset({_DRAFT, _ARCHIVED}),
    _ARCHIVED: frozenset({_DRAFT}),
}


def moves(current: str, approval_required: bool) -> tuple[str, ...]:
    """The states a workflow in `current` can be moved to under the approval setting."""
    closed = {_ACTIVE if approval_required else _IN_REVIEW} if current == _DRAFT else set()
    order = (_IN_REVIEW, _ACTIVE, _DRAFT, _ARCHIVED)
    return tuple(state for state in order if state in TRANSITIONS.get(current, frozenset()) - closed)


def _entry_guard(db: Session, user: User, project: Project, record_id: uuid.UUID, state: str) -> None:
    """Refuses (403) when `user` may not move the workflow into `state`: an approver activates where approval is required,
    otherwise an author makes the move.

    Raises:
        HTTPException: 403.
    """
    from app.modules.workflow_capture import approval
    from app.modules.workflow_capture._shared import RecordOwner, require_author

    owner = RecordOwner.of_project(project)
    if state == _ACTIVE and approval.resolve(db, owner).required:
        approval.require_approver(db, user, owner)
    else:
        require_author(db, user, owner, WORKFLOW_MANAGE_PERMISSION)


LIFECYCLES: dict[str, LifecycleDefinition] = {
    WORKFLOW_ARTEFACT_TYPE: LifecycleDefinition(
        label="Workflow", path=(_DRAFT, _IN_REVIEW, _ACTIVE), transitions=TRANSITIONS, labels=WORKFLOW_STATUS_LABEL,
        gated=(_ACTIVE,), entry_guard=_entry_guard, record_model=Workflow,
    ),
}
