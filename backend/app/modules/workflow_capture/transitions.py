"""
Module: modules.workflow_capture.transitions

Moving a workflow through its states, including the move a change to its content makes on its own.

Responsibilities:
- `transition`: one requested move, with its permission, approval and comment rules, its copy and its audit event.
- `reopen_for_change`: what a change to the content does first: an active workflow becomes a draft revision whose last
  active copy is still served, and a workflow under review stays there with the change recorded against its editor.
- `permitted_moves`: the moves a person is offered.

Design decisions:
- An edit is always accepted. Under review it advances `row_version`, which an approval quotes, so an approval of a page
  read before the change is refused and the approver reads the content again.
- A project may guard its reviews (`settings.REVIEW_GUARD`, off by default): the workflow is then shown as changed since
  submission, and whoever changed it during the review counts as its submitter for approval separation. The editors are
  recorded whatever the setting, so turning the guard on covers a review already open.
- Submitting and activating run the flow check, whatever the route to them, after the person's right to make the move.
- A copy is kept at each requested move except the one that starts a revision, whose content is the activation copy.
- A workflow whose diagrams something else calls is not archived (`calls`).
- Whether the creator may approve is the platform's approval separation setting; the person who submitted the workflow
  counts as a submitter beside its creator, as does whoever published content into an organisation workflow since it was
  last activated.
- The person returning a submission they did not make gives a comment, so the author learns why.

Dependencies: `lifecycles`, `approval`, `settings`, `validation`, `versions`; core `services.lifecycles`, `approval_separation`, `audit`.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User
from app.modules.workflow_capture import approval, calls, lifecycles, settings, validation, versions
from app.modules.workflow_capture._shared import RecordOwner, may_author, require_author
from app.modules.workflow_capture.constants import COMMENT_MAX, WORKFLOW_ARTEFACT_TYPE, WORKFLOW_MANAGE_PERMISSION
from app.modules.workflow_capture.enums import VersionEvent, WorkflowStatus
from app.modules.workflow_capture.errors import RuleError, VersionConflict
from app.modules.workflow_capture.models import Workflow, WorkflowDiagram
from app.services.approval_separation import enforce_record_approval, forget_approval_mark
from app.services.audit import log_event
from app.services.lifecycles import check_move

_DRAFT = WorkflowStatus.DRAFT.value
_IN_REVIEW = WorkflowStatus.IN_REVIEW.value
_ACTIVE = WorkflowStatus.ACTIVE.value
_ARCHIVED = WorkflowStatus.ARCHIVED.value


def _audit(db: Session, owner: RecordOwner, workflow: Workflow, action: str, actor: User, **detail: Any) -> None:
    """One audit event on the workflow: states, ids and version numbers only."""
    log_event(
        db, entity_type=WORKFLOW_ARTEFACT_TYPE, entity_id=workflow.id, action=action, actor_id=actor.id,
        detail=detail or None, **owner.place,
    )


def _locked(db: Session, owner: RecordOwner, workflow_id: uuid.UUID, row_version: int) -> Workflow:
    """The owner's workflow, locked, at the version the caller quotes.

    Raises:
        RuleError: 404 if absent; 409 for a stale `row_version`.
    """
    workflow = db.scalar(select(Workflow).where(Workflow.id == workflow_id, owner.holds(Workflow)).with_for_update())
    if workflow is None:
        raise RuleError("Workflow not found.", 404)
    if workflow.row_version != row_version:
        raise VersionConflict()
    return workflow


def _moved(workflow: Workflow, state: str) -> None:
    """Puts the workflow in `state`, forgets who changed it during a review and advances its version."""
    workflow.status = state
    workflow.review_editor_ids = []
    workflow.row_version += 1
    workflow.updated_at = datetime.now(UTC)


def reopen_for_change(db: Session, owner: RecordOwner, actor: User, workflow: Workflow) -> None:
    """Call before changing a workflow's content, with the workflow row locked. The caller commits.

    An active workflow becomes a draft and keeps serving its active copy. One in review stays in review: its version
    advances and the actor is recorded as having changed it. A draft or an archived workflow is unchanged.
    """
    if workflow.status == _ACTIVE:
        version = versions.activation_version(db, workflow, actor.id)
        workflow.active_version_id = version.id
        _moved(workflow, _DRAFT)
        _audit(db, owner, workflow, "reopened", actor, version_no=version.version_no)
    elif workflow.status == _IN_REVIEW:
        editor = str(actor.id)
        if editor not in workflow.review_editor_ids:
            workflow.review_editor_ids = [*workflow.review_editor_ids, editor]
            _audit(db, owner, workflow, "changed_in_review", actor)
        workflow.row_version += 1
        workflow.updated_at = datetime.now(UTC)


def review_guarded(db: Session, owner: RecordOwner) -> bool:
    """Whether changes made during a review are guarded for the owner's workflows."""
    return settings.resolve(db, owner, settings.REVIEW_GUARD).value == "true"


def submitter_of(db: Session, workflow: Workflow) -> uuid.UUID | None:
    """Who submitted the workflow for the review it is in, or `None`."""
    if workflow.status != _IN_REVIEW:
        return None
    version = versions.latest_of(db, workflow.id, VersionEvent.SUBMITTED)
    return None if version is None else version.created_by


def permitted_moves(
    db: Session, user: User, owner: RecordOwner, workflow: Workflow, resolved: approval.ResolvedApproval,
) -> list[str]:
    """The moves `user` may request. Whether they may approve their own submission is left to the approval itself."""
    author = may_author(db, user, owner, WORKFLOW_MANAGE_PERMISSION)
    approver = approval.may_approve(db, user, owner)

    def allowed(target: str) -> bool:
        if target == _ACTIVE and resolved.required:
            return approver
        if workflow.status == _IN_REVIEW and target == _DRAFT:
            return author or approver
        return author

    return [target for target in lifecycles.moves(workflow.status, resolved.required) if allowed(target)]


def transition(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, target: str, *, row_version: int,
    comment: str = "", via: str | None = None,
) -> Workflow:
    """Moves a workflow to `target`. The caller commits. `via` (`"mcp"`) marks the audit event of a move made through the
    MCP server.

    Raises:
        RuleError: 404 if absent; 409 for a stale `row_version` or a move that is not open; 400 for a missing or
            overlong comment.
        WorkflowInvalid: A submission or activation of content with errors.
        HTTPException: 403 when the person may not make the move, or may not approve their own submission.
    """
    workflow = _locked(db, owner, workflow_id, row_version)
    comment = comment.strip()
    if len(comment) > COMMENT_MAX:
        raise RuleError(f"A comment is at most {COMMENT_MAX} characters.", 400)
    current = workflow.status
    resolved = approval.resolve(db, owner)
    try:
        check_move(db, owner.project_id, WORKFLOW_ARTEFACT_TYPE, current, target, record_id=workflow.id)
    except ValueError as exc:
        raise RuleError(str(exc), 409) from exc
    if target not in lifecycles.moves(current, resolved.required):
        raise RuleError(
            "Approval is required: submit the workflow for review." if resolved.required
            else "Approval is not required: activate the workflow directly.", 409,
        )

    submitter = submitter_of(db, workflow)
    if target == _ACTIVE and resolved.required:
        approval.require_approver(db, actor, owner)
        enforce_record_approval(
            db, user=actor, artefact_type=WORKFLOW_ARTEFACT_TYPE, record=workflow, comment=comment or None,
            submitter=actor.id == submitter or (
                str(actor.id) in workflow.review_editor_ids and review_guarded(db, owner)
            ) or (owner.project is None and actor.id in versions.publishers_since_activation(db, workflow.id)),
        )
    elif current == _IN_REVIEW and target == _DRAFT:
        if not approval.may_approve(db, actor, owner):
            require_author(db, actor, owner, WORKFLOW_MANAGE_PERMISSION)
        if actor.id != submitter and not comment:
            raise RuleError("A comment is required to return a workflow that someone else submitted.", 400)
    else:
        require_author(db, actor, owner, WORKFLOW_MANAGE_PERMISSION)

    content: dict[str, Any] | None = None
    if target in (_IN_REVIEW, _ACTIVE):
        content = versions.content_of(db, workflow)
        validation.require_valid(db, owner, workflow.id, content)
    if target == _ARCHIVED:
        calls.require_not_called(
            db, actor, owner,
            list(db.scalars(select(WorkflowDiagram.id).where(WorkflowDiagram.workflow_id == workflow.id)
                            .order_by(WorkflowDiagram.id))),
            remedy="archiving the workflow", within_workflow=workflow.id,
        )

    event: VersionEvent | None
    if target == _ACTIVE:
        # An approval marks or clears self-approval itself; an activation without one leaves no earlier mark standing.
        if not resolved.required:
            forget_approval_mark(db, WORKFLOW_ARTEFACT_TYPE, workflow.id)
        workflow.active_version_id = None
        action, event = ("approved" if resolved.required else "activated"), VersionEvent.ACTIVATED
    elif target == _IN_REVIEW:
        action, event = "submitted", VersionEvent.SUBMITTED
    elif target == _ARCHIVED:
        workflow.active_version_id = None
        action, event = "archived", VersionEvent.ARCHIVED
    elif current == _IN_REVIEW:
        withdrawn = actor.id == submitter
        action = "withdrawn" if withdrawn else "returned_to_draft"
        event = VersionEvent.WITHDRAWN if withdrawn else VersionEvent.RETURNED
    elif current == _ARCHIVED:
        action, event = "reinstated", VersionEvent.REINSTATED
    else:
        reopen_for_change(db, owner, actor, workflow)
        db.flush()
        return workflow

    _moved(workflow, target)
    version = versions.keep(db, workflow, actor.id, event, comment, content=content)
    _audit(db, owner, workflow, action, actor, version_no=version.version_no, **({"via": via} if via else {}))
    db.flush()
    return workflow


def save_version(db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, comment: str) -> uuid.UUID:
    """Keeps a copy of the workflow as it stands and returns its id. The caller commits.

    Raises:
        RuleError: 404 if absent; 400 for an overlong comment.
    """
    workflow = db.scalar(select(Workflow).where(Workflow.id == workflow_id, owner.holds(Workflow)).with_for_update())
    if workflow is None:
        raise RuleError("Workflow not found.", 404)
    comment = comment.strip()
    if len(comment) > COMMENT_MAX:
        raise RuleError(f"A comment is at most {COMMENT_MAX} characters.", 400)
    version = versions.keep(db, workflow, actor.id, VersionEvent.SAVED, comment)
    _audit(db, owner, workflow, "version_saved", actor, version_no=version.version_no)
    return version.id
