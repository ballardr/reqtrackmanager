"""
Module: modules.workflow_capture.adopt

Adopting a proposal: an active proposal becomes the current workflow, optionally archiving the one it replaces.

Responsibilities:
- `preview`: what an adoption would do, and what stops it or the archive that can go with it.
- `adopt`: makes the move, in one transaction with the archive when it is asked for.
- `may_adopt`: whether a person is offered the move.

Design decisions:
- Adoption changes the workflow's perspective and records when; it is not a state, so the proposal stays active and
  keeps its history, links and code. The move is kept as a version, because the perspective is part of a version's content.
- Where approval is required the person needs the approver permission and the platform's approval separation applies, as
  to an activation, because adopting makes the design the way work is done. Otherwise an author may adopt.
- A current workflow does not call a proposed one (`calls`), so a proposal that calls an unadopted proposal is not adopted
  until those calls go.
- Archiving the previous current workflow is the person's choice and is unchecked by default. It runs through the ordinary
  archive move, with its own permission, audit event and refusal while its diagrams are called. It is offered only for a
  current workflow of the same project or organisation, because each owner's workflows are changed through that owner.
- Other proposals derived from the previous workflow are left alone.
- One audit event on the proposal, with ids only.

Dependencies: `approval`, `calls`, `derive` (ownership), `records`, `transitions`, `versions`; core
`services.approval_separation`, `audit`.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User
from app.modules.workflow_capture import approval, calls, derive, records, transitions, versions
from app.modules.workflow_capture._shared import RecordOwner, may_author, require_author
from app.modules.workflow_capture.constants import COMMENT_MAX, WORKFLOW_ARTEFACT_TYPE, WORKFLOW_MANAGE_PERMISSION
from app.modules.workflow_capture.enums import Perspective, VersionEvent, WorkflowStatus
from app.modules.workflow_capture.errors import RuleError, VersionConflict
from app.modules.workflow_capture.models import Workflow, WorkflowDiagram
from app.modules.workflow_capture.schemas import AdoptPreviewOut, AdoptRequest
from app.services.approval_separation import enforce_record_approval
from app.services.audit import log_event

_PROPOSED = Perspective.PROPOSED.value
_CURRENT = Perspective.CURRENT.value
_ACTIVE = WorkflowStatus.ACTIVE.value
_ARCHIVED = WorkflowStatus.ARCHIVED.value


def may_adopt(db: Session, user: User, owner: RecordOwner, workflow: Workflow, resolved: approval.ResolvedApproval) -> bool:
    """Whether `user` is offered the adoption of `workflow`: an active proposal, and the right to approve (where approval is
    required) or to manage workflows."""
    if workflow.perspective != _PROPOSED or workflow.status != _ACTIVE:
        return False
    return approval.may_approve(db, user, owner) if resolved.required else may_author(db, user, owner, WORKFLOW_MANAGE_PERMISSION)


def _previous(db: Session, owner: RecordOwner, workflow: Workflow) -> Workflow | None:
    """The current workflow of the same owner that `workflow` was derived from, or `None`."""
    if workflow.derived_from_workflow_id is None:
        return None
    source = db.get(Workflow, workflow.derived_from_workflow_id)
    if source is None or source.perspective != _CURRENT or source.status == _ARCHIVED:
        return None
    return source if derive.own_content(owner, source) else None


def preview(db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID) -> AdoptPreviewOut:
    """What adopting the proposal would do. Writes nothing.

    Raises:
        RuleError: 404 if the proposal is absent.
    """
    workflow = records.get_workflow(db, owner, workflow_id)
    refs = records.workflow_refs(db, actor, [workflow.derived_from_workflow_id] if workflow.derived_from_workflow_id else [])
    shown = refs.get(workflow.derived_from_workflow_id) if workflow.derived_from_workflow_id else None
    previous = _previous(db, owner, workflow)
    blocked = None
    if previous is not None:
        diagram_ids = list(db.scalars(
            select(WorkflowDiagram.id).where(WorkflowDiagram.workflow_id == previous.id).order_by(WorkflowDiagram.id)
        ))
        callers = [c for c in calls.used_by(db, diagram_ids) if c.workflow.id != previous.id]
        if callers:
            blocked = calls.caller_outs(db, actor, owner, callers)
    callees = calls.proposed_callees(db, [versions.content_of(db, workflow)])
    return AdoptPreviewOut(
        row_version=workflow.row_version, previous=None if shown is None or shown.locked else shown,
        previous_status=previous.status if previous is not None else None,
        can_archive_previous=previous is not None, archive_blocked_by=blocked,
        proposed_calls=list(records.workflow_refs(db, actor, [w.id for w in callees]).values()),
    )


def adopt(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, request: AdoptRequest, *, via: str | None = None,
) -> Workflow:
    """Makes an active proposal the current workflow. The caller commits. `via` (`"mcp"`) marks the audit event of an
    adoption made through the MCP server.

    Args:
        db: Active session.
        owner: The project or organisation of the proposal.
        actor: Who adopts it.
        workflow_id: The proposal.
        request: The `row_version` it was read at, whether to archive the previous current workflow, and a comment.

    Returns:
        The workflow, now current.

    Raises:
        RuleError: 404 if absent; 409 for a stale `row_version`, a workflow that is not an active proposal, a proposal that
            calls proposed workflows, or an archive of a workflow that cannot be archived; 400 for an overlong comment.
        DiagramCalled: The previous workflow's diagrams are called, so it cannot be archived.
        HTTPException: 403 without the right to adopt, or where approval separation refuses.
    """
    comment = request.comment.strip()
    if len(comment) > COMMENT_MAX:
        raise RuleError(f"A comment is at most {COMMENT_MAX} characters.", 400)
    workflow = records.get_workflow(db, owner, workflow_id, lock=True)
    if workflow.row_version != request.row_version:
        raise VersionConflict()
    if workflow.perspective != _PROPOSED:
        raise RuleError("Only a proposal can be adopted.", 409)
    if workflow.status != _ACTIVE:
        raise RuleError("Only an active proposal can be adopted. Activate it first.", 409)
    resolved = approval.resolve(db, owner)
    if resolved.required:
        approval.require_approver(db, actor, owner)
        enforce_record_approval(
            db, user=actor, artefact_type=WORKFLOW_ARTEFACT_TYPE, record=workflow, comment=comment or None,
        )
    else:
        require_author(db, actor, owner, WORKFLOW_MANAGE_PERMISSION)
    callees = calls.proposed_callees(db, [versions.content_of(db, workflow)])
    if callees:
        named = ", ".join(w.unique_code for w in callees)
        raise RuleError(
            f"{calls.CURRENT_CALLS_PROPOSED} This proposal calls {named}. Remove those calls, or adopt those proposals first.",
            409,
        )
    previous = _previous(db, owner, workflow)
    archived = False
    if request.archive_previous:
        if previous is None:
            raise RuleError("There is no current workflow of this project or organisation to archive.", 409)
        locked = records.get_workflow(db, owner, previous.id, lock=True)
        transitions.transition(db, owner, actor, locked.id, _ARCHIVED, row_version=locked.row_version, comment=comment)
        archived = True

    workflow.perspective = _CURRENT
    workflow.adopted_at = datetime.now(UTC)
    workflow.row_version += 1
    workflow.updated_at = workflow.adopted_at
    version = versions.keep(db, workflow, actor.id, VersionEvent.ADOPTED, comment)
    log_event(
        db, entity_type=WORKFLOW_ARTEFACT_TYPE, entity_id=workflow.id, action="adopted", actor_id=actor.id,
        detail={"version_no": version.version_no, "archived_previous": archived, **({"via": via} if via else {})},
        **owner.place,
    )
    db.flush()
    return workflow
