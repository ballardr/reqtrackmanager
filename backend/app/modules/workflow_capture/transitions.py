"""
Module: modules.workflow_capture.transitions

Moving a workflow through its states, the lock on an Approved workflow and the revision that lifts it.

Responsibilities:
- `transition`: one requested move, with its permission, approval and comment rules, its copy and its audit event.
- `require_unlocked`, `begin_change`: what every change to a workflow's settings or content calls first. An Approved
  workflow refuses it (`WorkflowLocked`); one under review records the change against its editor.
- `start_revision`, `revise`: the explicit move from Approved to a draft revision whose last approved copy is still
  served.
- `permitted_moves`: the moves a person is offered.

Design decisions:
- Approved is read-only, settings and content alike, until *Start revision*. Its accountable owner, tags, places, links,
  comments, attachments and archiving are not changes to what was approved and stay open.
- Restoring a version and publishing into an Approved organisation workflow are chosen by the person with that effect
  stated, so each starts the revision itself (`revise`) in the same transaction before it writes.
- An edit under review is accepted. It advances `row_version`, which an approval quotes, so an approval of a page
  read before the change is refused and the approver reads the content again.
- A project may guard its reviews (`settings.REVIEW_GUARD`, off by default): the workflow is then shown as changed since
  submission, and whoever changed it during the review counts as its submitter for approval separation. The editors are
  recorded whatever the setting, so turning the guard on covers a review already open.
- Submitting and approving run the flow check, whatever the route to them, after the person's right to make the move.
- Approval is always required: only an approver approves, and the platform's approval separation setting decides whether
  the creator or the submitter may. Under review is optional (`lifecycles`); a project that turns it off approves a draft.
- A copy is kept at each requested move except the one that starts a revision, whose content is the approval copy.
- A workflow that something else calls is not archived or withdrawn (`calls`).
- Approving a workflow withdraws the workflows it replaces (`supersession`) after the approval is recorded; a refusal there
  leaves the approval standing.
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
from app.modules.workflow_capture import approval, calls, lifecycles, settings, supersession, validation, versions
from app.modules.workflow_capture._shared import RecordOwner, may_author, require_author
from app.modules.workflow_capture.constants import COMMENT_MAX, WORKFLOW_ARTEFACT_TYPE, WORKFLOW_MANAGE_PERMISSION
from app.modules.workflow_capture.enums import VersionEvent, WorkflowStatus
from app.modules.workflow_capture.errors import RuleError, VersionConflict, WorkflowLocked
from app.modules.workflow_capture.models import Workflow
from app.services.approval_separation import enforce_record_approval
from app.services.audit import log_event
from app.services.lifecycles import check_move, effective_moves, lifecycle_for

_DRAFT = WorkflowStatus.DRAFT.value
_IN_REVIEW = WorkflowStatus.UNDER_REVIEW.value
_APPROVED = WorkflowStatus.APPROVED.value
_WITHDRAWN = WorkflowStatus.WITHDRAWN.value
_ABANDONED = WorkflowStatus.ABANDONED.value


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


def require_unlocked(workflow: Workflow) -> None:
    """Refuses a change to an Approved workflow.

    Raises:
        WorkflowLocked: 409 naming *Start revision*.
    """
    if workflow.status == _APPROVED:
        raise WorkflowLocked()


def begin_change(db: Session, owner: RecordOwner, actor: User, workflow: Workflow) -> None:
    """Call before changing a workflow's settings or content, with the workflow row locked. The caller commits.

    An Approved workflow refuses the change. One under review stays under review: its version advances and the actor is
    recorded as having changed it. A draft or an archived workflow is unchanged.

    Raises:
        WorkflowLocked: 409 when the workflow is Approved.
    """
    require_unlocked(workflow)
    if workflow.status == _IN_REVIEW:
        editor = str(actor.id)
        if editor not in workflow.review_editor_ids:
            workflow.review_editor_ids = [*workflow.review_editor_ids, editor]
            _audit(db, owner, workflow, "changed_in_review", actor)
        workflow.row_version += 1
        workflow.updated_at = datetime.now(UTC)


def revise(db: Session, owner: RecordOwner, actor: User, workflow: Workflow, *, via: str | None = None) -> bool:
    """Starts a revision when the workflow is Approved, with the row locked, and does nothing otherwise. The caller commits.

    The workflow becomes a draft that keeps serving its approved copy.

    Returns:
        Whether a revision was started.
    """
    if workflow.status != _APPROVED:
        return False
    version = versions.approval_version(db, workflow, actor.id)
    workflow.approved_version_id = version.id
    _moved(workflow, _DRAFT)
    _audit(db, owner, workflow, "revision_started", actor, version_no=version.version_no, **({"via": via} if via else {}))
    return True


def start_revision(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, *, row_version: int, via: str | None = None,
) -> Workflow:
    """The explicit move from Approved to a draft revision. The caller commits.

    Raises:
        RuleError: 404 if absent; 409 for a stale `row_version` or a workflow that is not Approved.
        HTTPException: 403 when the person may not manage workflows.
    """
    workflow = _locked(db, owner, workflow_id, row_version)
    if workflow.status != _APPROVED:
        raise RuleError("Only an approved workflow can start a revision.", 409)
    require_author(db, actor, owner, WORKFLOW_MANAGE_PERMISSION)
    revise(db, owner, actor, workflow, via=via)
    db.flush()
    return workflow


def review_guarded(db: Session, owner: RecordOwner) -> bool:
    """Whether changes made during a review are guarded for the owner's workflows."""
    return settings.resolve(db, owner, settings.REVIEW_GUARD).value == "true"


def submitter_of(db: Session, workflow: Workflow) -> uuid.UUID | None:
    """Who submitted the workflow for the review it is in, or `None`."""
    if workflow.status != _IN_REVIEW:
        return None
    version = versions.latest_of(db, workflow.id, VersionEvent.SUBMITTED)
    return None if version is None else version.created_by


def _lifecycle(db: Session, owner: RecordOwner):
    """The owner's resolved lifecycle for workflows; none for an organisation, which has no project to configure it."""
    return None if owner.project is None else lifecycle_for(db, owner.project.id, WORKFLOW_ARTEFACT_TYPE)


def _moves_from(resolved: Any, workflow: Workflow) -> list[str]:
    """The states the workflow can move to under `resolved` (Under review stepped over where it is off); an organisation's own
    workflow keeps the full path."""
    if workflow.status in (_WITHDRAWN, _ABANDONED):
        return []
    if resolved is None:
        moves = effective_moves(lifecycles.LIFECYCLES[WORKFLOW_ARTEFACT_TYPE], (), workflow.status)
    else:
        moves = effective_moves(resolved.definition, resolved.disabled, workflow.status)
    return [move for move in moves if move != _ABANDONED]


def next_moves(db: Session, owner: RecordOwner, workflow: Workflow) -> list[str]:
    """The states the workflow can move to under the owner's lifecycle settings."""
    return _moves_from(_lifecycle(db, owner), workflow)


def review_step_on(db: Session, owner: RecordOwner) -> bool:
    """Whether the owner's workflows pass through Under review: an organisation's own always do, a project's unless it
    turned the step off."""
    resolved = _lifecycle(db, owner)
    return resolved is None or _IN_REVIEW not in resolved.disabled


def offered_path(db: Session, user: User, owner: RecordOwner, workflow: Workflow) -> tuple[list[str], bool]:
    """The moves `user` may request and whether the workflow passes through Under review, resolving the lifecycle once.
    Whether they may approve their own submission is left to the approval itself."""
    resolved = _lifecycle(db, owner)
    author = may_author(db, user, owner, WORKFLOW_MANAGE_PERMISSION)
    approver = approval.may_approve(db, user, owner, workflow)

    def allowed(target: str) -> bool:
        if target == _APPROVED:
            return approver
        if workflow.status == _IN_REVIEW and target == _DRAFT:
            return author or approver
        return author

    moves = [target for target in _moves_from(resolved, workflow) if allowed(target)]
    return moves, resolved is None or _IN_REVIEW not in resolved.disabled


def permitted_moves(db: Session, user: User, owner: RecordOwner, workflow: Workflow) -> list[str]:
    """The moves `user` may request."""
    return offered_path(db, user, owner, workflow)[0]


def transition(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, target: str, *, row_version: int,
    comment: str = "", via: str | None = None, outcomes: list[supersession.Outcome] | None = None,
    via_withdrawal: bool = False,
) -> Workflow:
    """Moves a workflow to `target`. The caller commits. `via` (`"mcp"`) marks the audit event of a move made through the
    MCP server. An approval also withdraws the workflows the approved one replaces (`supersession`); `outcomes`, when given,
    receives what happened to each. A move to Withdrawn is made by `services.withdrawal` (`via_withdrawal`), which writes the
    reason and the audit event; a request for the value `archived` is the archive move.

    Raises:
        RuleError: 404 if absent; 409 for a stale `row_version` or a move that is not open; 400 for a missing or
            overlong comment.
        WorkflowInvalid: A submission or approval of content with errors.
        HTTPException: 403 when the person may not make the move, or may not approve their own submission.
    """
    if target == "archived":
        return archive(db, owner, actor, workflow_id, row_version=row_version, comment=comment, via=via)
    if target in (_WITHDRAWN, _ABANDONED) and not via_withdrawal:
        raise RuleError("A workflow is withdrawn with Withdraw and abandoned with Abandon, which record the reason.", 409)
    workflow = _locked(db, owner, workflow_id, row_version)
    comment = comment.strip()
    if len(comment) > COMMENT_MAX:
        raise RuleError(f"A comment is at most {COMMENT_MAX} characters.", 400)
    current = workflow.status
    if current in (_WITHDRAWN, _ABANDONED) and not via_withdrawal:
        raise RuleError("A withdrawn or abandoned workflow is reinstated, reopened or restarted with its own action.", 409)
    if target == _ABANDONED and workflow.approved_version_id is not None:
        raise RuleError("A workflow with a pending revision keeps its approved version; discard the revision first.", 409)
    try:
        check_move(db, owner.project_id, WORKFLOW_ARTEFACT_TYPE, current, target, record_id=workflow.id)
    except ValueError as exc:
        raise RuleError(str(exc), 409) from exc

    submitter = submitter_of(db, workflow)
    if target == _APPROVED and current == _WITHDRAWN:
        approval.require_approver(db, actor, owner, workflow)
    elif target == _APPROVED:
        approval.require_approver(db, actor, owner, workflow)
        enforce_record_approval(
            db, user=actor, artefact_type=WORKFLOW_ARTEFACT_TYPE, record=workflow, comment=comment or None,
            submitter=actor.id == submitter or (
                str(actor.id) in workflow.review_editor_ids and review_guarded(db, owner)
            ) or (owner.project is None and actor.id in versions.publishers_since_approval(db, workflow.id)),
        )
    elif current == _IN_REVIEW and target == _DRAFT:
        if not approval.may_approve(db, actor, owner, workflow):
            require_author(db, actor, owner, WORKFLOW_MANAGE_PERMISSION)
        if actor.id != submitter and not comment:
            raise RuleError("A comment is required to return a workflow that someone else submitted.", 400)
    else:
        require_author(db, actor, owner, WORKFLOW_MANAGE_PERMISSION)

    content: dict[str, Any] | None = None
    if target in (_IN_REVIEW, _APPROVED) and current != _WITHDRAWN:
        content = versions.content_of(db, workflow)
        validation.require_valid(db, owner, workflow.id, content)
    if target in (_WITHDRAWN, _ABANDONED):
        calls.require_not_called(
            db, actor, owner,
            [workflow.id],
            remedy="withdrawing the workflow" if target == _WITHDRAWN else "abandoning the workflow",
            within_workflow=workflow.id,
        )

    event: VersionEvent | None
    if target == _APPROVED and current == _WITHDRAWN:
        workflow.approved_version_id = None
        action, event = "reinstated", VersionEvent.REINSTATED
    elif target == _APPROVED:
        workflow.approved_version_id = None
        action, event = "approved", VersionEvent.APPROVED
    elif target == _IN_REVIEW:
        action, event = "submitted", VersionEvent.SUBMITTED
    elif target == _WITHDRAWN:
        workflow.approved_version_id = None
        action, event = "left_use", VersionEvent.LEFT_USE
    elif target == _ABANDONED:
        action, event = "abandoned", VersionEvent.ABANDONED
    elif current == _IN_REVIEW:
        withdrawn = actor.id == submitter
        action = "withdrawn" if withdrawn else "returned_to_draft"
        event = VersionEvent.WITHDRAWN if withdrawn else VersionEvent.RETURNED
    elif current in (_WITHDRAWN, _ABANDONED):
        action, event = "restarted", VersionEvent.REINSTATED
    else:
        revise(db, owner, actor, workflow, via=via)
        db.flush()
        return workflow

    _moved(workflow, target)
    version = versions.keep(db, workflow, actor.id, event, comment, content=content)
    if not via_withdrawal:
        _audit(db, owner, workflow, action, actor, version_no=version.version_no, **({"via": via} if via else {}))
    db.flush()
    if target == _APPROVED and current != _WITHDRAWN and owner.project is not None:
        archived = supersession.archive_replaced(db, owner, actor, workflow, via=via)
        if outcomes is not None:
            outcomes.extend(archived)
    return workflow


def archive(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, *, row_version: int, comment: str = "",
    via: str | None = None,
) -> Workflow:
    """Archives a workflow through the standard end (`services.withdrawal.archive_record`): an approved one is withdrawn with
    the reason Retired and any other is abandoned. A pending revision is discarded first, and a workflow something calls is
    not ended (`calls`). The caller commits.

    Raises:
        RuleError: 404 if absent; 409 for a stale `row_version`, a workflow already ended or a called one.
        HTTPException: 403 when the person may not manage workflows.
    """
    from app.services import withdrawal

    workflow = _locked(db, owner, workflow_id, row_version)
    if workflow.status in (_WITHDRAWN, _ABANDONED):
        raise RuleError("This workflow is already withdrawn or abandoned.", 409)
    require_author(db, actor, owner, WORKFLOW_MANAGE_PERMISSION)
    calls.require_not_called(db, actor, owner, [workflow.id], remedy="archiving the workflow", within_workflow=workflow.id)
    if workflow.approved_version_id is not None:
        from app.modules.workflow_capture import restore  # deferred: restore imports this module

        workflow = restore.discard_revision(
            db, owner, actor, workflow.id, row_version=workflow.row_version, delete_links=True,
        )
    withdrawal.archive_record(db, actor, WORKFLOW_ARTEFACT_TYPE, workflow.id, comment.strip() or None)
    db.flush()
    return workflow


def unarchive(db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, *, row_version: int) -> Workflow:
    """Restores a withdrawn or abandoned workflow through `services.withdrawal.unarchive_record`: a withdrawn one is reinstated
    inside the reinstate window and an abandoned one returns to Draft. The caller commits.

    Raises:
        RuleError: 404 if absent; 409 for a stale `row_version` or a workflow that is not withdrawn or abandoned.
        HTTPException: 403 when the person may not manage workflows.
    """
    from app.services import withdrawal

    workflow = _locked(db, owner, workflow_id, row_version)
    if workflow.status not in (_WITHDRAWN, _ABANDONED):
        raise RuleError("This workflow is not withdrawn or abandoned.", 409)
    require_author(db, actor, owner, WORKFLOW_MANAGE_PERMISSION)
    withdrawal.unarchive_record(db, actor, WORKFLOW_ARTEFACT_TYPE, workflow.id)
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
