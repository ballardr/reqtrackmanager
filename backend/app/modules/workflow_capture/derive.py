"""
Module: modules.workflow_capture.derive

Deriving a proposal from a workflow: a new draft workflow that starts as a copy of its source's content.

Responsibilities:
- `derive`: makes the proposal, with its diagrams, lanes, stages, steps, connections, calls and default failure mode.
- `own_content`: whether a reader owns the source, and so which of its contents they may take.

Design decisions:
- A separate workflow, not a variant or a version: it has its own owner, lifecycle, approval, links, tags and history.
  The only trace of the source is `derived_from_workflow_id` and the version that records the derivation.
- No step lineage: every record is new, so a step gets a code of its own. Links, comments, tags, places and the
  attachments other than the pictures the text shows stay with the source. Steps are numbered afresh because a proposal
  removes, combines and adds steps, so a mapping from old to new steps would be wrong as often as right.
- The source may be the same project's, an ancestor's or a descendant's that the person can open, or the organisation's
  (`records.may_derive_from`); an organisation's proposal derives only from the organisation's workflows.
- The approved content is copied by default, because the source describes how work is done; a person who owns the source
  may ask for its draft revision. A reader who does not own it is only ever shown the approved version.
- A lane keeps its actor where the proposal's owner can name that record, and loses it otherwise (a record of another
  project cannot be named). A call that cannot stand from the proposal is left out, as when content is restored.
- The result is a draft, whatever the source's state, so the proposal passes its own flow check and approval.
- One audit event on the proposal, with ids and counts only.

Dependencies: `actors`, `calls`, `content_copy`, `publish` (the content choice and the pictures), `records`, `restore`
(the replay of the content), `versions`; core `services.sequences`, `principals`, `audit`.
"""

from __future__ import annotations

import copy
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models.principal import PrincipalType
from app.models.user import User
from app.modules.workflow_capture import actors, content_copy, publish, records, restore, versions
from app.modules.workflow_capture._shared import RecordOwner, require_author
from app.modules.workflow_capture.constants import (
    NAME_MAX,
    STEP_MANAGE_PERMISSION,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_CODE_PREFIX,
    WORKFLOW_MANAGE_PERMISSION,
)
from app.modules.workflow_capture.enums import Perspective, PublishSource, VersionEvent, WorkflowStatus
from app.modules.workflow_capture.errors import RuleError
from app.modules.workflow_capture.models import Workflow
from app.modules.workflow_capture.schemas import DeriveRequest
from app.services.audit import log_event
from app.services.principals import PrincipalRef, principal_columns
from app.services.sequences import generate_unique_code

_SUFFIX = " (proposed)"


def own_content(owner: RecordOwner, source: Workflow) -> bool:
    """Whether `source` belongs to the project or organisation the request is made from."""
    if owner.project is not None:
        return source.project_id == owner.project.id
    return source.organization_id == owner.organization_id


def _chosen(
    db: Session, owner: RecordOwner, source: Workflow, choice: PublishSource | None,
) -> dict[str, Any]:
    """The source content to copy.

    Raises:
        RuleError: 409 for a draft revision a reader who does not own the source asks for, or a version it lacks.
    """
    contents = publish.contents_of(db, source)
    if not own_content(owner, source):
        # A reader sees the approved version only; a workflow never approved shows its rows as they are.
        contents = {PublishSource.APPROVED: contents[PublishSource.APPROVED]} if PublishSource.APPROVED in contents else contents
    wanted = choice or next(iter(contents))
    if wanted not in contents:
        raise RuleError("This workflow has no such version to derive from.", 409)
    return contents[wanted]


def _drop_publish_keys(content: dict[str, Any]) -> None:
    """Removes the keys that match records on a republish, so the proposal's records get keys of their own."""
    for diagram in content["diagrams"]:
        diagram.pop("publish_key", None)
        for kind in ("lanes", "stages", "steps"):
            for entry in diagram[kind]:
                entry.pop("publish_key", None)


def _lane_actors(content: dict[str, Any]) -> set[tuple[str, uuid.UUID]]:
    return {
        (lane["actor_type"], uuid.UUID(lane["actor_id"]))
        for diagram in content["diagrams"] for lane in diagram["lanes"] if lane.get("actor_id")
    }


def derive(db: Session, owner: RecordOwner, actor: User, request: DeriveRequest) -> Workflow:
    """Makes a draft proposal from a workflow. The caller commits.

    Args:
        db: Active session.
        owner: The project or organisation the proposal will belong to.
        actor: Who derives it; they own the proposal.
        request: The source and, optionally, a title and which content to copy.

    Returns:
        The proposal.

    Raises:
        RuleError: 400 for a source that does not exist or may not be used here, or a title that is too long; 409 for a
            version the source does not have.
        HTTPException: 403 without both manage permissions.
    """
    require_author(db, actor, owner, WORKFLOW_MANAGE_PERMISSION)
    require_author(db, actor, owner, STEP_MANAGE_PERMISSION)
    source = db.get(Workflow, request.source_workflow_id)
    if source is None or not records.may_derive_from(db, owner, actor, source):
        raise RuleError(records.SOURCE_REFUSED, 400)
    content = copy.deepcopy(_chosen(db, owner, source, request.source))
    title = (request.title or "").strip() or f"{source.title[: NAME_MAX - len(_SUFFIX)]}{_SUFFIX}"
    if len(title) > NAME_MAX:
        raise RuleError(f"A title is at most {NAME_MAX} characters.", 400)
    kept = actors.existing(db, owner, _lane_actors(content))
    cleared = len(_lane_actors(content) - kept)
    content.update(title=title, perspective=Perspective.PROPOSED.value, derived_from_workflow_id=str(source.id))
    _drop_publish_keys(content)
    content_copy.remap(content, content_copy.new_ids(content), actor.id)

    proposal = Workflow(
        **owner.columns,
        unique_code=generate_unique_code(db, owner.code_owner, WORKFLOW_ARTEFACT_TYPE, WORKFLOW_CODE_PREFIX),
        title=title, perspective=Perspective.PROPOSED.value, status=WorkflowStatus.DRAFT.value, creator_id=actor.id,
        derived_from_workflow_id=source.id, **principal_columns("owner", PrincipalRef(type=PrincipalType.USER, id=actor.id)),
    )
    db.add(proposal)
    db.flush()
    pictures = publish.copy_pictures(db, actor, owner, source, proposal, content)
    restore.apply_content(db, owner, actor, proposal, content, set(), by="derive")
    versions.keep(db, proposal, actor.id, VersionEvent.DERIVED, source_workflow_id=source.id)
    steps = sum(len(diagram["steps"]) for diagram in content["diagrams"])
    log_event(
        db, entity_type=WORKFLOW_ARTEFACT_TYPE, entity_id=proposal.id, action="derived", actor_id=actor.id,
        detail={
            "source_workflow_id": str(source.id), "diagrams": len(content["diagrams"]), "steps": steps,
            "pictures": pictures, "actors_cleared": cleared,
        },
        **owner.place,
    )
    db.flush()
    return proposal
