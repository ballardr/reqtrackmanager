"""
Module: modules.workflow_capture.copying

Copy workflow: a new draft workflow that starts as a copy of another workflow's content, optionally replacing it.

Responsibilities:
- `copy_workflow`: makes the copy, with its lanes, areas, stages, steps, connections, calls and default failure mode.
- `may_copy_from`: whether a reader may take a workflow's content into the owner the copy will belong to.
- `own_content`: whether a reader owns the source, and so which of its contents they may take.

Design decisions:
- A separate workflow, not a variant or a version: it has its own owner, lifecycle, approval, links, tags and history. The
  only trace of the source is the version that records the copy and, when asked, a *Supersedes* link (`supersession`).
- No step lineage: every record is new, so a step gets a code of its own. Links, comments, tags, places and the
  attachments other than the pictures the text shows stay with the source. Steps are numbered afresh because a copy
  removes, combines and adds steps, so a mapping from old to new steps would be wrong as often as right.
- The source may be the same project's, an ancestor's or a descendant's that the person can open, or the organisation's
  (`may_copy_from`); an organisation's copy is made only from the organisation's workflows.
- The approved content is copied by default, because the source describes how work is done; a person who owns the source
  may ask for its draft revision. A reader who does not own it is only ever shown the approved version.
- A lane keeps its actor where the copy's owner can name that record, and loses it otherwise (a record of another
  project cannot be named). A call that cannot stand from the copy is left out, as when content is restored.
- The result is a draft, whatever the source's state, so the copy passes its own flow check and approval.
- Replacing the source is optional and only between workflows of one project (`supersession.require_replaceable`), so a
  copy never silently archives a workflow of another project.
- One audit event on the copy, with ids and counts only.

Dependencies: `actors`, `content_copy`, `publish` (the content choice and the pictures), `restore` (the replay of the
content), `supersession`, `versions`; core `services.sequences`, `principals`, `audit`, `link_nesting`,
`project_hierarchy`.
"""

from __future__ import annotations

import copy
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models.principal import PrincipalType
from app.models.user import User
from app.modules.registry import is_module_subcomponent_enabled
from app.modules.workflow_capture import actors, content_copy, publish, restore, supersession, versions
from app.modules.workflow_capture._shared import RecordOwner, organization_workflows_enabled, require_author
from app.modules.workflow_capture.constants import (
    NAME_MAX,
    STEP_MANAGE_PERMISSION,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_CAPTURE_MODULE_KEY,
    WORKFLOW_CODE_PREFIX,
    WORKFLOW_MANAGE_PERMISSION,
    WORKFLOW_SUBCOMPONENT_KEY,
)
from app.modules.workflow_capture.enums import PublishSource, VersionEvent, WorkflowStatus
from app.modules.workflow_capture.errors import RuleError
from app.modules.workflow_capture.models import Workflow
from app.modules.workflow_capture.schemas import CopyRequest
from app.services.audit import log_event
from app.services.link_nesting import can_open_project
from app.services.principals import PrincipalRef, principal_columns
from app.services.project_hierarchy import get_descendant_project_ids, get_project_chain_ids
from app.services.sequences import generate_unique_code

#: The answer for a source workflow that does not exist and for one that may not be used, which must read the same.
SOURCE_REFUSED = "The source workflow does not exist or cannot be used here."
_SUFFIX = " (copy)"


def may_copy_from(db: Session, owner: RecordOwner, actor: User, source: Workflow) -> bool:
    """Whether a workflow of `owner` may be copied from `source` by `actor`."""
    if source.organization_id is not None:
        if source.organization_id != owner.organization_id:
            return False
        return owner.project is None or organization_workflows_enabled(db, owner.organization_id)
    if owner.project is None or source.project_id is None:
        return False
    if source.project_id == owner.project.id:
        return True
    related = set(get_project_chain_ids(db, owner.project.id)) | get_descendant_project_ids(db, owner.project.id)
    return (
        source.project_id in related
        and can_open_project(db, actor.id, source.project_id)
        and is_module_subcomponent_enabled(db, source.project_id, WORKFLOW_CAPTURE_MODULE_KEY, WORKFLOW_SUBCOMPONENT_KEY)
    )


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
        raise RuleError("This workflow has no such version to copy.", 409)
    return contents[wanted]


def _drop_publish_keys(content: dict[str, Any]) -> None:
    """Removes the keys that match records on a republish, so the copy's records get keys of their own."""
    for kind in ("lanes", "areas", "stages", "steps"):
        for entry in content[kind]:
            entry.pop("publish_key", None)


def _lane_actors(content: dict[str, Any]) -> set[tuple[str, uuid.UUID]]:
    return {
        (lane["actor_type"], uuid.UUID(lane["actor_id"]))
        for lane in content["lanes"] if lane.get("actor_id")
    }


def copy_workflow(db: Session, owner: RecordOwner, actor: User, request: CopyRequest) -> Workflow:
    """Makes a draft workflow that starts as a copy of another, and the link that says it replaces it when asked. The
    caller commits.

    Args:
        db: Active session.
        owner: The project or organisation the copy will belong to.
        actor: Who copies it; they own the copy.
        request: The source and, optionally, a title, which content to copy and whether the copy replaces the source.

    Returns:
        The copy.

    Raises:
        RuleError: 400 for a source that does not exist or may not be used here, or a title that is too long; 409 for a
            version the source does not have, or a replacement the source cannot take (`supersession`).
        HTTPException: 403 without both manage permissions.
    """
    require_author(db, actor, owner, WORKFLOW_MANAGE_PERMISSION)
    require_author(db, actor, owner, STEP_MANAGE_PERMISSION)
    source = db.get(Workflow, request.source_workflow_id)
    if source is None or not may_copy_from(db, owner, actor, source):
        raise RuleError(SOURCE_REFUSED, 400)
    if request.replaces:
        supersession.require_replaceable(owner, source)
    content = copy.deepcopy(_chosen(db, owner, source, request.source))
    title = (request.title or "").strip() or f"{source.title[: NAME_MAX - len(_SUFFIX)]}{_SUFFIX}"
    if len(title) > NAME_MAX:
        raise RuleError(f"A title is at most {NAME_MAX} characters.", 400)
    kept = actors.existing(db, owner, _lane_actors(content))
    cleared = len(_lane_actors(content) - kept)
    content.update(title=title)
    _drop_publish_keys(content)
    content_copy.remap(content, content_copy.new_ids(content), actor.id)

    created = Workflow(
        **owner.columns,
        unique_code=generate_unique_code(db, owner.code_owner, WORKFLOW_ARTEFACT_TYPE, WORKFLOW_CODE_PREFIX),
        title=title, status=WorkflowStatus.DRAFT.value, creator_id=actor.id,
        **principal_columns("owner", PrincipalRef(type=PrincipalType.USER, id=actor.id)),
    )
    db.add(created)
    db.flush()
    pictures = publish.copy_pictures(db, actor, owner, source, created, content)
    applied = restore.apply_content(db, owner, actor, created, content, set(), by="copy")
    versions.keep(db, created, actor.id, VersionEvent.COPIED, source_workflow_id=source.id)
    if request.replaces:
        supersession.supersede(db, owner, actor, created, source)
    log_event(
        db, entity_type=WORKFLOW_ARTEFACT_TYPE, entity_id=created.id, action="copied", actor_id=actor.id,
        detail={
            "source_workflow_id": str(source.id), "steps": len(content["steps"]), "pictures": pictures,
            "actors_cleared": cleared, "replaces": request.replaces, "type_cleared": applied.type_cleared,
        },
        **owner.place,
    )
    db.flush()
    return created
