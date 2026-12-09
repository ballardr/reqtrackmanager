"""
Module: modules.workflow_capture.publish

Publishing a project workflow to the organisation: an independent, organisation-owned copy of its content.

Responsibilities:
- `preview`: what a publish would copy, what cannot cross and needs a choice, and what it would replace.
- `publish`: makes the copy, or a new version of the copy the source already has.
- `copies_of` / `copy_for_republish`: the organisation workflows published from a project workflow.

Design decisions:
- A copy, not a move or a share: the source is unchanged except that its history keeps what was published.
- Content only. Links, comments, tags, places, the owner and attachments other than the pictures the text shows stay in
  the project, and `derived_from_workflow_id` is not carried. A lane keeps an actor the organisation owns; one that
  belongs to the project is cleared, the lane keeping its name.
- The approved content is published unless the draft is asked for; a workflow never approved publishes its draft.
- An organisation workflow calls only organisation workflows. A call to anything else is the publisher's choice: the
  organisation copy of the called workflow where there is one, otherwise a plain step.
- Publishing again replaces the content of the one copy that takes it, matching diagrams, lanes, stages and steps by
  `publish_key`, so a matched step keeps its code, links, comments and tags. The copy as it stood is kept first.
- The result is a draft, whatever the source's state, so the organisation's flow check and approval setting apply, and
  the publisher counts as a submitter for approval separation.
- Needs a view of the source and both manage permissions at organisation level. One audit event, listed by the project
  and by the organisation, with ids and counts only.

Dependencies: `actors`, `restore` (the replay of a copy), `calls`, `versions`, `transitions`, `bpmn_write`; core `services.files`,
`markdown_images`, `audit`.
"""

from __future__ import annotations

import copy
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.file import FileAsset
from app.models.principal import PrincipalType
from app.models.user import User
from app.modules.workflow_capture import actors, bpmn_write, calls, records, restore, transitions, versions
from app.modules.workflow_capture._shared import (
    RecordOwner,
    may_author,
    organization_owner,
    organization_workflows_enabled,
    require_author,
)
from app.modules.workflow_capture.constants import (
    STEP_MANAGE_PERMISSION,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_CODE_PREFIX,
    WORKFLOW_MANAGE_PERMISSION,
)
from app.modules.workflow_capture.enums import PublishSource, StepType, VersionEvent, WorkflowStatus
from app.modules.workflow_capture.errors import RuleError, StepsInUse, VersionConflict
from app.modules.workflow_capture.models import (
    Workflow,
    WorkflowDiagram,
    WorkflowFile,
    WorkflowLane,
    WorkflowStage,
    WorkflowStep,
    WorkflowVersion,
)
from app.modules.workflow_capture.schemas import (
    PublishActorOut,
    PublishCallOut,
    PublishPreviewOut,
    PublishRequest,
    PublishTargetOut,
    WorkflowRef,
)
from app.services.audit import log_event
from app.services.files import read_file, upload_file
from app.services.markdown_images import replace_picture
from app.services.markdown_text import image_references
from app.services.principals import PrincipalRef, principal_columns
from app.services.sequences import generate_unique_code

#: The fields whose Markdown may show a picture (`long_text.PICTURES`).
_PICTURE_FIELDS = ("purpose", "description", "default_failure_description")

_NOT_ENABLED = "Organisation workflows are not switched on for this organisation."


def organization_side(db: Session, user: User, owner: RecordOwner) -> RecordOwner | None:
    """The organisation of a project's workflows when `user` may publish to it, else `None`."""
    if owner.project is None or not organization_workflows_enabled(db, owner.organization_id):
        return None
    target = organization_owner(db, owner.organization_id)
    allowed = may_author(db, user, target, WORKFLOW_MANAGE_PERMISSION) and may_author(
        db, user, target, STEP_MANAGE_PERMISSION,
    )
    return target if allowed else None


def _require_publisher(db: Session, user: User, owner: RecordOwner) -> RecordOwner:
    """The organisation to publish to.

    Raises:
        RuleError: 404 for an organisation's own workflow; 409 while organisation workflows are off.
        HTTPException: 403.
    """
    if owner.project is None:
        raise RuleError("Only a project's workflow can be published to the organisation.", 404)
    if not organization_workflows_enabled(db, owner.organization_id):
        raise RuleError(_NOT_ENABLED, 409)
    target = organization_owner(db, owner.organization_id)
    require_author(db, user, target, WORKFLOW_MANAGE_PERMISSION)
    require_author(db, user, target, STEP_MANAGE_PERMISSION)
    return target


def copies_of(db: Session, source: Workflow) -> list[Workflow]:
    """The organisation workflows published from `source`, in code order."""
    return list(db.scalars(
        select(Workflow).where(
            Workflow.published_from_workflow_id == source.id, Workflow.organization_id.is_not(None),
        ).order_by(Workflow.unique_code, Workflow.id)
    ))


def copy_for_republish(db: Session, organization_id: uuid.UUID, source_id: uuid.UUID) -> Workflow | None:
    """The organisation workflow that publishing `source_id` again replaces, or `None`."""
    return db.scalar(
        select(Workflow).where(
            Workflow.published_from_workflow_id == source_id, Workflow.organization_id == organization_id,
            Workflow.takes_republish.is_(True),
        ).order_by(Workflow.unique_code, Workflow.id).limit(1)
    )


def _contents(db: Session, source: Workflow) -> dict[PublishSource, dict[str, Any]]:
    """The content a publish may take, the default first: the approved version, and the draft where it differs."""
    live = versions.content_of(db, source)
    if source.status == WorkflowStatus.ACTIVE.value:
        return {PublishSource.APPROVED: live}
    served = db.get(WorkflowVersion, source.active_version_id) if source.active_version_id else None
    if served is None:
        return {PublishSource.DRAFT: live}
    return {PublishSource.APPROVED: served.content, PublishSource.DRAFT: live}


@dataclass(frozen=True)
class _CallToChoose:
    """A call that cannot be carried as it is.

    Attributes:
        step: The step entry of the published content.
        diagram_name: The diagram holding the step.
        target_id: The diagram it calls in the project.
        replacement: The diagram of the called workflow's organisation copy that stands for it, with that copy.
    """

    step: Mapping[str, Any]
    diagram_name: str
    target_id: uuid.UUID
    replacement: tuple[WorkflowDiagram, Workflow] | None


def _replacement(
    db: Session, user: User, owner: RecordOwner, target_id: uuid.UUID,
) -> tuple[WorkflowDiagram, Workflow] | None:
    """The organisation diagram standing for a called project diagram, when its workflow has been published and `user`
    can open it."""
    target = db.get(WorkflowDiagram, target_id)
    if target is None or calls.refs(db, user, owner, [target_id])[target_id].locked:
        return None
    published = copy_for_republish(db, owner.organization_id, target.workflow_id)
    if published is None or published.status == WorkflowStatus.ARCHIVED.value:
        return None
    found = db.scalar(select(WorkflowDiagram).where(
        WorkflowDiagram.workflow_id == published.id, WorkflowDiagram.publish_key == target.publish_key,
    ).order_by(WorkflowDiagram.position, WorkflowDiagram.id).limit(1))
    return None if found is None else (found, published)


def _calls_to_choose(
    db: Session, user: User, owner: RecordOwner, content: Mapping[str, Any],
) -> list[_CallToChoose]:
    """The calls that point neither inside the workflow nor at an organisation workflow."""
    own = {d["id"] for d in content["diagrams"]}
    found: list[_CallToChoose] = []
    for diagram in content["diagrams"]:
        for step in diagram["steps"]:
            if not step.get("called_diagram_id") or step["called_diagram_id"] in own:
                continue
            target_id = uuid.UUID(step["called_diagram_id"])
            organization_id = db.scalar(
                select(Workflow.organization_id).join(WorkflowDiagram, WorkflowDiagram.workflow_id == Workflow.id)
                .where(WorkflowDiagram.id == target_id)
            )
            if organization_id == owner.organization_id:
                continue
            found.append(_CallToChoose(step, diagram["name"], target_id, _replacement(db, user, owner, target_id)))
    return found


@dataclass
class _Translated:
    """A project workflow's content in the organisation's terms.

    Attributes:
        content: The content, as `restore` replays it.
        plain_steps: Step ids (of `content`) whose call is dropped.
        replaced_calls: How many calls point at an organisation copy instead.
        cleared_actors: The lanes whose actor belongs to the project: `(diagram name, lane name, actor)`.
    """

    content: dict[str, Any]
    plain_steps: set[uuid.UUID] = field(default_factory=set)
    replaced_calls: int = 0
    cleared_actors: list[tuple[str, str, tuple[str, uuid.UUID]]] = field(default_factory=list)


def _clear_project_actors(db: Session, owner: RecordOwner, result: _Translated) -> None:
    """Leaves on each lane only an actor the organisation owns."""
    named = [
        (diagram["name"], lane, (lane["actor_type"], uuid.UUID(lane["actor_id"])))
        for diagram in result.content["diagrams"] for lane in diagram["lanes"] if lane.get("actor_id")
    ]
    if not named:
        return
    kept = actors.organization_owned(db, owner, [ref for _, _, ref in named])
    for diagram_name, lane, ref in named:
        if ref not in kept:
            lane["actor_type"] = lane["actor_id"] = None
            result.cleared_actors.append((diagram_name, lane["name"], ref))


def _target_ids(db: Session, target: Workflow | None) -> dict[str, dict[str, uuid.UUID]]:
    """The copy's records by `publish_key`, per kind, so publishing again reuses them. Deleted steps are included."""
    found: dict[str, dict[str, uuid.UUID]] = {"diagrams": {}, "lanes": {}, "stages": {}, "steps": {}}
    if target is None:
        return found
    diagrams = records.diagrams_of(db, target.id)
    found["diagrams"] = {str(d.publish_key): d.id for d in diagrams}
    ids = [d.id for d in diagrams]
    if not ids:
        return found
    models: tuple[tuple[str, type[WorkflowLane] | type[WorkflowStage] | type[WorkflowStep]], ...] = (
        ("lanes", WorkflowLane), ("stages", WorkflowStage), ("steps", WorkflowStep),
    )
    for kind, model in models:
        rows = db.execute(
            select(model.publish_key, model.id).where(model.diagram_id.in_(ids)).order_by(model.created_at, model.id)
        )
        found[kind] = {str(key): record_id for key, record_id in rows}
    return found


def _translate(
    db: Session, owner: RecordOwner, actor: User, source_content: Mapping[str, Any], target: Workflow | None,
    choices: Mapping[uuid.UUID, str], to_choose: list[_CallToChoose],
) -> _Translated:
    """The source content with the copy's ids: those the copy already has for a `publish_key`, new ones otherwise.

    Args:
        choices: What to do with each call in `to_choose`, by source step id; a call without one becomes a plain step.
    """
    known = _target_ids(db, target)
    content = copy.deepcopy(dict(source_content))
    ids: dict[str, str] = {}

    def assign(kind: str, entry: Mapping[str, Any]) -> None:
        # `pop`, so two source records with the same key never become one record of the copy.
        ids[entry["id"]] = str(known[kind].pop(entry["publish_key"], None) or uuid.uuid4())

    for diagram in content["diagrams"]:
        assign("diagrams", diagram)
        for kind in ("lanes", "stages", "steps"):
            for entry in diagram[kind]:
                assign(kind, entry)
    pending = {call.step["id"]: call for call in to_choose}
    result = _Translated(content)
    now = datetime.now(UTC).isoformat()
    for diagram in content["diagrams"]:
        diagram["id"] = ids[diagram["id"]]
        for kind in ("lanes", "stages"):
            for entry in diagram[kind]:
                entry["id"] = ids[entry["id"]]
        for step in diagram["steps"]:
            source_id = step["id"]
            step.update(
                id=ids[source_id], code=None, creator_id=str(actor.id), created_at=now,
                lane_id=ids[step["lane_id"]] if step["lane_id"] else None,
                stage_id=ids[step["stage_id"]] if step["stage_id"] else None,
            )
            called = step.get("called_diagram_id")
            call = pending.get(source_id)
            if call is not None:
                if choices.get(uuid.UUID(source_id)) == "organization" and call.replacement is not None:
                    step["called_diagram_id"] = str(call.replacement[0].id)
                    result.replaced_calls += 1
                else:
                    step["called_diagram_id"] = None
                    result.plain_steps.add(uuid.UUID(step["id"]))
                    if step["step_type"] == StepType.CALL_ACTIVITY.value:
                        step["step_type"] = StepType.TASK.value
            elif called:
                step["called_diagram_id"] = ids.get(called, called)
        for flow in diagram["flows"]:
            flow["source_step_id"] = ids[flow["source_step_id"]]
            flow["target_step_id"] = ids[flow["target_step_id"]]
    handler = content["default_failure_step_id"]
    content["default_failure_step_id"] = ids.get(handler) if handler else None
    content["derived_from_workflow_id"] = None
    _clear_project_actors(db, owner, result)
    return result


def _pictures(db: Session, source: Workflow, content: Mapping[str, Any]) -> list[FileAsset]:
    """The source's attachments that the content's text shows, by name."""
    shown = {ref.file_id for name in _PICTURE_FIELDS for ref in image_references(content[name])}
    if not shown:
        return []
    return list(db.scalars(
        select(FileAsset).join(WorkflowFile, WorkflowFile.file_id == FileAsset.id)
        .where(WorkflowFile.workflow_id == source.id, FileAsset.id.in_(shown))
        .order_by(FileAsset.filename, FileAsset.id)
    ))


def _copy_pictures(
    db: Session, actor: User, owner: RecordOwner, source: Workflow, target: Workflow, content: dict[str, Any],
) -> int:
    """Attaches a copy of each shown picture to `target` and points the content's text at the copies. A picture the
    target already has (same name and bytes) is used again. Returns how many files were added."""
    held = list(db.scalars(
        select(FileAsset).join(WorkflowFile, WorkflowFile.file_id == FileAsset.id)
        .where(WorkflowFile.workflow_id == target.id).order_by(FileAsset.created_at, FileAsset.id)
    ))
    added = 0
    for asset in _pictures(db, source, content):
        data = read_file(asset)
        same = next(
            (h for h in held if h.filename == asset.filename and h.size_bytes == len(data) and read_file(h) == data), None,
        )
        if same is None:
            same = upload_file(
                db, organization_id=owner.organization_id, uploaded_by=actor.id, filename=asset.filename,
                content_type=asset.content_type, data=data, is_org_resource=True,
            )
            db.flush()
            db.add(WorkflowFile(workflow_id=target.id, file_id=same.id, linked_by=actor.id, created_at=same.created_at))
            added += 1
        for name in _PICTURE_FIELDS:
            content[name] = replace_picture(content[name], asset.id, same.id)
    db.flush()
    return added


def _published_versions(db: Session, target: Workflow) -> tuple[WorkflowVersion | None, int]:
    """The copy's version made by the last publish, and how many versions the organisation has made since."""
    last = versions.latest_of(db, target.id, VersionEvent.PUBLISHED_FROM_PROJECT)
    since = [v for v in versions.list_of(db, target.id) if last is None or v.version_no > last.version_no]
    return last, len(since)


def _counts(content: Mapping[str, Any]) -> dict[str, int]:
    diagrams = content["diagrams"]
    return {
        "diagrams": len(diagrams),
        "lanes": sum(len(d["lanes"]) for d in diagrams),
        "stages": sum(len(d["stages"]) for d in diagrams),
        "steps": sum(len(d["steps"]) for d in diagrams),
        "flows": sum(len(d["flows"]) for d in diagrams),
    }


def preview(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, source_choice: PublishSource | None = None,
) -> PublishPreviewOut:
    """What publishing would do; writes nothing the caller commits.

    Raises:
        RuleError: 404 if absent or the owner is an organisation; 409 while organisation workflows are off, or for a
            version the workflow does not have.
        HTTPException: 403.
    """
    organization = _require_publisher(db, actor, owner)
    source = records.get_workflow(db, owner, workflow_id)
    contents = _contents(db, source)
    chosen = source_choice or next(iter(contents))
    if chosen not in contents:
        raise RuleError("This workflow has no such version to publish.", 409)
    content = contents[chosen]
    to_choose = _calls_to_choose(db, actor, owner, content)
    refs = calls.refs(db, actor, owner, [call.target_id for call in to_choose])
    existing = copy_for_republish(db, organization.organization_id, source.id)
    target_out: PublishTargetOut | None = None
    translated = _translate(db, owner, actor, content, existing, {}, to_choose)
    seen = actors.visible(db, actor, owner, [ref for _, _, ref in translated.cleared_actors])
    if existing is not None:
        last, since = _published_versions(db, existing)
        target_out = PublishTargetOut(
            id=existing.id, organization_id=organization.organization_id, unique_code=existing.unique_code,
            title=existing.title, status=existing.status, row_version=existing.row_version,
            changed_since_publish=last is None or last.content != versions.content_of(db, existing),
            versions_since_publish=since,
            removed_linked_steps=[code for _, code in restore.linked_and_absent(db, existing, translated.content)],
        )
    return PublishPreviewOut(
        row_version=source.row_version, source=chosen, sources=list(contents),
        **_counts(content), pictures=[asset.filename for asset in _pictures(db, source, content)],
        cleared_actors=[
            PublishActorOut(diagram_name=diagram_name, lane_name=lane_name, actor=actors.actor_out(ref, seen.get(ref)))
            for diagram_name, lane_name, ref in translated.cleared_actors
        ],
        calls=[
            PublishCallOut(
                step_id=uuid.UUID(call.step["id"]), step_code=call.step.get("code") or "", step_name=call.step["name"],
                diagram_name=call.diagram_name, call=refs[call.target_id],
                organization_copy=None if call.replacement is None else WorkflowRef(
                    id=call.replacement[1].id, unique_code=call.replacement[1].unique_code,
                    title=call.replacement[1].title, organization_id=organization.organization_id,
                ),
                organization_diagram_name=None if call.replacement is None else call.replacement[0].name,
            )
            for call in to_choose
        ],
        target=target_out,
    )


def _new_copy(db: Session, organization: RecordOwner, actor: User, content: Mapping[str, Any], source: Workflow,
              takes_republish: bool) -> Workflow:
    """An empty organisation workflow for the content to be put into, owned by the publisher."""
    workflow = Workflow(
        **organization.columns,
        unique_code=generate_unique_code(db, organization.code_owner, WORKFLOW_ARTEFACT_TYPE, WORKFLOW_CODE_PREFIX),
        title=content["title"], perspective=content["perspective"], status=WorkflowStatus.DRAFT.value,
        creator_id=actor.id, published_from_workflow_id=source.id, takes_republish=takes_republish,
        **principal_columns("owner", PrincipalRef(type=PrincipalType.USER, id=actor.id)),
    )
    db.add(workflow)
    db.flush()
    return workflow


def publish(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, request: PublishRequest,
) -> Workflow:
    """Publishes a project workflow and returns the organisation workflow. The caller commits.

    Raises:
        RuleError: 404 if absent; 409 for a stale version of either workflow, a version that does not exist, no copy to
            replace or an archived one, or while organisation workflows are off; 400 for a call without a usable choice.
        StepsInUse: Steps of the copy that would go have links or comments and `removed_steps` was not given.
        DiagramCalled: A diagram of the copy that would go is called by another workflow.
        HTTPException: 403.
    """
    organization = _require_publisher(db, actor, owner)
    source = records.get_workflow(db, owner, workflow_id, lock=True)
    if source.row_version != request.row_version:
        raise VersionConflict()
    contents = _contents(db, source)
    if request.source not in contents:
        raise RuleError("This workflow has no such version to publish.", 409)
    content = contents[request.source]
    to_choose = _calls_to_choose(db, actor, owner, content)
    for call in to_choose:
        choice = request.calls.get(uuid.UUID(call.step["id"]))
        if choice is None:
            raise RuleError("Choose what to do with each call the organisation copy cannot keep.", 400)
        if choice == "organization" and call.replacement is None:
            raise RuleError("A called workflow has no organisation copy to use.", 400)

    existing = copy_for_republish(db, organization.organization_id, source.id)
    updating = request.mode == "update"
    keep: set[uuid.UUID] = set()
    if updating:
        if existing is None:
            raise RuleError("This workflow has no organisation copy to publish a new version of.", 409)
        target = records.get_workflow(db, organization, existing.id, lock=True)
        if target.row_version != request.target_row_version:
            raise VersionConflict()
        if target.status == WorkflowStatus.ARCHIVED.value:
            raise RuleError("The organisation copy is archived. Reinstate it, or publish a separate copy.", 409)
        translated = _translate(db, owner, actor, content, target, request.calls, to_choose)
        used = restore.linked_and_absent(db, target, translated.content)
        if used and request.removed_steps is None:
            raise StepsInUse(used, "Publish again, choosing whether to keep or delete them.")
        if request.removed_steps == "keep":
            keep = {step_id for step_id, _ in used}
        versions.keep(db, target, actor.id, VersionEvent.BEFORE_REPUBLISH)
        transitions.reopen_for_change(db, organization, actor, target)
        target.status = WorkflowStatus.DRAFT.value
        target.row_version += 1
    else:
        translated = _translate(db, owner, actor, content, None, request.calls, to_choose)
        target = _new_copy(db, organization, actor, translated.content, source, existing is None)

    published = versions.keep(
        db, source, actor.id, VersionEvent.PUBLISHED, "Published to organisation", content=content,
    )
    pictures = _copy_pictures(db, actor, organization, source, target, translated.content)
    restore.apply_content(db, organization, actor, target, translated.content, keep, by="publish")
    _redraw(db, target, translated.plain_steps)
    target.updated_at = datetime.now(UTC)
    version = versions.keep(
        db, target, actor.id, VersionEvent.PUBLISHED_FROM_PROJECT, source_workflow_id=source.id,
        source_version_no=published.version_no,
    )
    assert owner.project is not None
    log_event(
        db, entity_type=WORKFLOW_ARTEFACT_TYPE, entity_id=target.id,
        action="published_again" if updating else "published", actor_id=actor.id,
        project_id=owner.project.id, organization_id=organization.organization_id, organization_control=True,
        detail={
            "source_workflow_id": str(source.id), "source_version_no": published.version_no,
            "version_no": version.version_no, "steps": _counts(translated.content)["steps"],
            "calls_replaced": translated.replaced_calls, "calls_dropped": len(translated.plain_steps),
            "pictures": pictures, "actors_cleared": len(translated.cleared_actors),
        },
    )
    db.flush()
    return target


def _redraw(db: Session, target: Workflow, step_ids: set[uuid.UUID]) -> None:
    """Draws each step whose call was dropped as the type it now is."""
    if not step_ids:
        return
    diagrams = {d.id: d for d in records.diagrams_of(db, target.id, drawings=True)}
    for step in db.scalars(
        select(WorkflowStep).where(WorkflowStep.id.in_(step_ids)).order_by(WorkflowStep.unique_code, WorkflowStep.id)
    ):
        diagram = diagrams[step.diagram_id]
        if not records.is_blueprint(diagram):
            bpmn_write.redraw_step(diagram, step)
    db.flush()
