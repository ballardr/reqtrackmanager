"""
Module: modules.workflow_capture.supersession

*Supersedes*: a workflow that replaces another, and the archive of the replaced workflow when the replacement is approved.

Responsibilities:
- `supersede` / `remove`: make and remove the *Supersedes* link from a replacing workflow to the one it replaces.
- `require_replaceable`: the rules for what a workflow may replace (one workflow of the same project, never itself and
  never in a cycle).
- `replaces_of` / `replaced_by_of`: the workflows on each side of the link, as a reader may see them.
- `archive_replaced`: takes out of use what an approved workflow replaces (an approved one is withdrawn with the reason
  Superseded, any other archived), and reports each outcome.

Design decisions:
- The link is a module-seeded, dedicated-endpoint type: the generic link actions neither offer nor delete it, and only
  these functions make it, so a status never changes through a link someone drew by hand.
- Project workflows of one project only. An organisation workflow takes no links, and archiving a workflow of another
  project would need that project's archive permission and approval rules, so the replaced workflow is a workflow of the
  replacing workflow's project.
- Archiving is a consequence of approval, not part of it: it runs the archive move with its own gate, permission, "used by"
  rule and audit event inside a savepoint, and a refusal leaves the replaced workflow as it was and is reported with its
  reason, never forced and never silent. The approval stands either way.
- Making the link on a workflow that is already Approved archives the replaced workflow at once, by the same rules.
- A workflow may replace several workflows and be replaced by several; a replacement that would close a cycle is refused.

Dependencies: `transitions` (imported when archiving, which `transitions` itself calls), `shapes`, `records`; core
`services.relationships`, `link_types`, `audit`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.user import User
from app.modules.workflow_capture import shapes
from app.modules.workflow_capture._shared import RecordOwner, require_author
from app.modules.workflow_capture.constants import (
    SUPERSEDED_BY_LINK_NAME,
    SUPERSEDES_LINK_NAME,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_MANAGE_PERMISSION,
)
from app.modules.workflow_capture.enums import WorkflowStatus
from app.modules.workflow_capture.errors import RuleError
from app.modules.workflow_capture.models import Workflow
from app.modules.workflow_capture.schemas import ArchiveOutcomeOut, WorkflowRef
from app.services import withdrawal
from app.services.audit import log_event
from app.services.end_reasons import REASON_REPLACED, REASON_SUPERSEDED
from app.services.link_types import ensure_org_link_type, get_org_link_type
from app.services.relationships import create_link, delete_link, get_link_between, link_rows_by_record

#: The longest chain of replacements followed when looking for a cycle.
_MAX_CHAIN = 100


@dataclass(frozen=True)
class Outcome:
    """What happened to one replaced workflow when its replacement was approved."""

    workflow: Workflow
    archived: bool
    reason: str = ""


def require_replaceable(owner: RecordOwner, replaced: Workflow) -> None:
    """Refuses a replaced workflow that the owner's workflows cannot replace.

    Raises:
        RuleError: 409 for an organisation workflow (it takes no links) or a workflow of another project.
    """
    if owner.project is None:
        raise RuleError("An organisation workflow takes no links, so it cannot replace another workflow.", 409)
    if replaced.project_id != owner.project.id:
        raise RuleError("A workflow can replace a workflow of its own project only.", 409)


def _targets(db: Session, organization_id: uuid.UUID, workflow_id: uuid.UUID, *, outgoing: bool) -> list[uuid.UUID]:
    """The workflows `workflow_id` replaces (`outgoing`) or is replaced by, in the order the links were made."""
    link_type = get_org_link_type(db, organization_id, SUPERSEDES_LINK_NAME)
    if link_type is None:
        return []
    found: list[uuid.UUID] = []
    for is_source, row in link_rows_by_record(db, WORKFLOW_ARTEFACT_TYPE, [workflow_id])[workflow_id]:
        if row.link_type_id != link_type.id or row.source_type != WORKFLOW_ARTEFACT_TYPE or row.target_type != WORKFLOW_ARTEFACT_TYPE:
            continue
        if is_source == outgoing:
            found.append(row.target_id if outgoing else row.source_id)
    return found


def replaces_of(db: Session, user: User, owner: RecordOwner, workflow: Workflow) -> list[WorkflowRef]:
    """The workflows `workflow` replaces, as `user` may see them."""
    ids = _targets(db, owner.organization_id, workflow.id, outgoing=True)
    refs = shapes.workflow_refs(db, user, ids)
    return [refs[i] for i in ids if i in refs]


def replaced_by_of(db: Session, user: User, owner: RecordOwner, workflow: Workflow) -> list[WorkflowRef]:
    """The workflows that replace `workflow`, as `user` may see them."""
    ids = _targets(db, owner.organization_id, workflow.id, outgoing=False)
    refs = shapes.workflow_refs(db, user, ids)
    return [refs[i] for i in ids if i in refs]


def _reaches(db: Session, organization_id: uuid.UUID, start: uuid.UUID, wanted: uuid.UUID) -> bool:
    """Whether `wanted` is among what `start` replaces, directly or through a chain of replacements."""
    seen: set[uuid.UUID] = set()
    frontier = [start]
    for _ in range(_MAX_CHAIN):
        if not frontier:
            return False
        following: list[uuid.UUID] = []
        for workflow_id in frontier:
            for other in _targets(db, organization_id, workflow_id, outgoing=True):
                if other == wanted:
                    return True
                if other not in seen:
                    seen.add(other)
                    following.append(other)
        frontier = following
    return True


def _outcome_out(db: Session, user: User, outcome: Outcome) -> ArchiveOutcomeOut:
    refs = shapes.workflow_refs(db, user, [outcome.workflow.id])
    return ArchiveOutcomeOut(
        workflow=refs.get(outcome.workflow.id, WorkflowRef(id=outcome.workflow.id, locked=True)),
        archived=outcome.archived, reason=outcome.reason,
    )


def outcomes_out(db: Session, user: User, outcomes: list[Outcome]) -> list[ArchiveOutcomeOut]:
    """`outcomes` as the API answers them."""
    return [_outcome_out(db, user, o) for o in outcomes]


def supersede(
    db: Session, owner: RecordOwner, actor: User, replacing: Workflow, replaced: Workflow, *, via: str | None = None,
) -> list[Outcome]:
    """Records that `replacing` replaces `replaced`, and archives `replaced` at once when `replacing` is Approved. The
    caller commits.

    Args:
        db: Active session.
        owner: The project of both workflows.
        actor: Who makes the link; they need the manage permission.
        replacing: The workflow that takes over.
        replaced: The workflow it replaces.
        via: `"mcp"` when the request came through the MCP server.

    Returns:
        What happened to `replaced` when it was archived at once; empty when `replacing` is not Approved.

    Raises:
        RuleError: 409 for a workflow replacing itself, a pair that is already linked, a cycle, or a workflow that cannot
            be replaced (`require_replaceable`).
        HTTPException: 403 without the manage permission.
    """
    require_author(db, actor, owner, WORKFLOW_MANAGE_PERMISSION)
    require_replaceable(owner, replacing)
    require_replaceable(owner, replaced)
    assert owner.project is not None
    if replacing.id == replaced.id:
        raise RuleError("A workflow cannot replace itself.", 409)
    link_type = ensure_org_link_type(db, owner.organization_id, SUPERSEDES_LINK_NAME, SUPERSEDED_BY_LINK_NAME)
    if get_link_between(
        db, source_type=WORKFLOW_ARTEFACT_TYPE, source_id=replacing.id, target_type=WORKFLOW_ARTEFACT_TYPE,
        target_id=replaced.id, link_type_id=link_type.id,
    ) is not None:
        raise RuleError("This workflow already replaces that one.", 409)
    if _reaches(db, owner.organization_id, replaced.id, replacing.id):
        raise RuleError("That would make the workflows replace each other.", 409)
    create_link(
        db, source_type=WORKFLOW_ARTEFACT_TYPE, source_id=replacing.id, target_type=WORKFLOW_ARTEFACT_TYPE,
        target_id=replaced.id, link_type_id=link_type.id, created_by=actor.id, enforce_rules=False,
        project_id=owner.project.id,
    )
    log_event(
        db, entity_type=WORKFLOW_ARTEFACT_TYPE, entity_id=replacing.id, action="superseded", actor_id=actor.id,
        detail={"replaced_workflow_id": str(replaced.id)}, **owner.place,
    )
    db.flush()
    if replacing.status == WorkflowStatus.APPROVED.value:
        return archive_replaced(db, owner, actor, replacing, only=replaced.id, via=via)
    return []


def remove(db: Session, owner: RecordOwner, actor: User, replacing: Workflow, replaced: Workflow) -> None:
    """Removes the record that `replacing` replaces `replaced`. A workflow already archived stays archived. The caller
    commits.

    Raises:
        RuleError: 404 when `replacing` does not replace `replaced`.
        HTTPException: 403 without the manage permission.
    """
    require_author(db, actor, owner, WORKFLOW_MANAGE_PERMISSION)
    link_type = get_org_link_type(db, owner.organization_id, SUPERSEDES_LINK_NAME)
    link = None if link_type is None else get_link_between(
        db, source_type=WORKFLOW_ARTEFACT_TYPE, source_id=replacing.id, target_type=WORKFLOW_ARTEFACT_TYPE,
        target_id=replaced.id, link_type_id=link_type.id,
    )
    if link is None:
        raise RuleError("This workflow does not replace that one.", 404)
    delete_link(db, link)
    log_event(
        db, entity_type=WORKFLOW_ARTEFACT_TYPE, entity_id=replacing.id, action="supersession_removed", actor_id=actor.id,
        detail={"replaced_workflow_id": str(replaced.id)}, **owner.place,
    )
    db.flush()


def archive_replaced(
    db: Session, owner: RecordOwner, actor: User, replacing: Workflow, *, only: uuid.UUID | None = None,
    via: str | None = None,
) -> list[Outcome]:
    """Ends the workflows `replacing` replaces (or only `only`) that are still in use: an approved one is withdrawn with the
    reason Superseded and any other is abandoned with the reason Replaced, naming `replacing` as the successor. A workflow
    that cannot be ended (something calls it, the lifecycle or the actor's permission refuses) stays as it was and the
    outcome says why. The caller commits.

    Returns:
        One outcome for each workflow it tried, in the order the links were made.
    """
    from app.modules.workflow_capture import restore  # deferred: restore imports the transitions

    outcomes: list[Outcome] = []
    for replaced_id in _targets(db, owner.organization_id, replacing.id, outgoing=True):
        if only is not None and replaced_id != only:
            continue
        replaced = db.get(Workflow, replaced_id)
        if replaced is None or not replaced.in_use:
            continue
        try:
            with db.begin_nested():
                if replaced.status == WorkflowStatus.APPROVED.value:
                    withdrawal.withdraw(
                        db, actor, WORKFLOW_ARTEFACT_TYPE, replaced.id, withdrawal.EndRequest(
                            reason_kind=REASON_SUPERSEDED, note=f"Replaced by {replacing.unique_code}.",
                            successor_type=WORKFLOW_ARTEFACT_TYPE, successor_id=replacing.id,
                        ),
                    )
                else:
                    if replaced.approved_version_id is not None:
                        replaced = restore.discard_revision(
                            db, owner, actor, replaced.id, row_version=replaced.row_version, delete_links=True,
                        )
                    ended = withdrawal.withdraw if replaced.status == WorkflowStatus.APPROVED.value else withdrawal.abandon
                    ended(
                        db, actor, WORKFLOW_ARTEFACT_TYPE, replaced.id, withdrawal.EndRequest(
                            reason_kind=REASON_SUPERSEDED if replaced.status == WorkflowStatus.APPROVED.value else REASON_REPLACED,
                            note=f"Replaced by {replacing.unique_code}.",
                            successor_type=WORKFLOW_ARTEFACT_TYPE, successor_id=replacing.id,
                        ),
                    )
            outcomes.append(Outcome(replaced, True))
        except RuleError as exc:
            outcomes.append(Outcome(replaced, False, str(exc)))
        except HTTPException as exc:
            outcomes.append(Outcome(replaced, False, str(exc.detail)))
    if outcomes:
        log_event(
            db, entity_type=WORKFLOW_ARTEFACT_TYPE, entity_id=replacing.id, action="replaced_archived", actor_id=actor.id,
            detail={
                "archived": [str(o.workflow.id) for o in outcomes if o.archived],
                "kept": [str(o.workflow.id) for o in outcomes if not o.archived],
            },
            **owner.place,
        )
    db.flush()
    return outcomes
