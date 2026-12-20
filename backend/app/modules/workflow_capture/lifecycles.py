"""
Module: modules.workflow_capture.lifecycles

The state path of a workflow as a `LifecycleDefinition`: Draft, Under review, Approved, with Withdrawn off the path.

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

from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules.registry import STATE_KIND_APPROVED, STATE_KIND_WITHDRAWN, LifecycleDefinition, StateAccess
from app.modules.workflow_capture.constants import WORKFLOW_ARTEFACT_TYPE, WORKFLOW_MANAGE_PERMISSION
from app.modules.workflow_capture.enums import WORKFLOW_STATUS_LABEL, WorkflowStatus
from app.modules.workflow_capture.models import Workflow

_DRAFT = WorkflowStatus.DRAFT.value
_UNDER_REVIEW = WorkflowStatus.UNDER_REVIEW.value
_APPROVED = WorkflowStatus.APPROVED.value
_WITHDRAWN = WorkflowStatus.WITHDRAWN.value

TRANSITIONS: dict[str, frozenset[str]] = {
    _DRAFT: frozenset({_UNDER_REVIEW}),
    _UNDER_REVIEW: frozenset({_APPROVED, _DRAFT}),
    _APPROVED: frozenset({_DRAFT, _WITHDRAWN}),
    _WITHDRAWN: frozenset({_APPROVED, _DRAFT}),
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


def _access() -> StateAccess:
    """The `StateAccess` of a workflow: its status is a column on the record and moves through `transitions.transition` with
    `via_withdrawal`, which leaves the reason and the audit event to `services.withdrawal`; the archive flag is cleared before
    a restart."""

    def current(db: Session, record_id: uuid.UUID) -> str | None:
        workflow = db.get(Workflow, record_id)
        return None if workflow is None else workflow.status

    def move(db: Session, user: User, record_id: uuid.UUID, target: str, note: str | None) -> None:
        from app.modules.workflow_capture import transitions
        from app.modules.workflow_capture._shared import RecordOwner
        from app.modules.workflow_capture.errors import RuleError

        workflow = db.get(Workflow, record_id)
        if workflow is None:
            raise ValueError("The workflow does not exist.")
        project = db.get(Project, workflow.project_id) if workflow.project_id else None
        organization = db.get(Organization, workflow.organization_id) if project is None else None
        if project is not None:
            owner = RecordOwner.of_project(project)
        elif organization is not None:
            owner = RecordOwner.of_organization(organization)
        else:
            raise ValueError("The workflow has no owner.")
        try:
            transitions.transition(
                db, owner, user, record_id, target, row_version=workflow.row_version, comment=note or "", via_withdrawal=True,
            )
        except RuleError as exc:
            raise ValueError(str(exc)) from exc

    def is_archived(db: Session, record_id: uuid.UUID) -> bool:
        workflow = db.get(Workflow, record_id)
        return workflow is not None and workflow.is_archived

    def set_archived(db: Session, user: User, record_id: uuid.UUID, archived: bool) -> None:
        from app.modules.workflow_capture import transitions

        workflow = db.get(Workflow, record_id)
        if workflow is not None:
            transitions.set_archive_flag(workflow, user, archived)

    return StateAccess(current=current, move=move, is_archived=is_archived, set_archived=set_archived)


LIFECYCLES: dict[str, LifecycleDefinition] = {
    WORKFLOW_ARTEFACT_TYPE: LifecycleDefinition(
        label="Workflow", path=(_DRAFT, _UNDER_REVIEW, _APPROVED), transitions=TRANSITIONS, labels=WORKFLOW_STATUS_LABEL,
        optional=(_UNDER_REVIEW,), gated=(_APPROVED,), entry_guard=_entry_guard, record_model=Workflow, access=_access(),
        state_kinds={_APPROVED: STATE_KIND_APPROVED, _WITHDRAWN: STATE_KIND_WITHDRAWN},
    ),
}
