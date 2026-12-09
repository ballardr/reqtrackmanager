"""
Module: modules.workflow_capture.restore

Putting a kept copy of a workflow back: restoring a version as a draft, and discarding a revision.

Responsibilities:
- `restore_version`: the copy becomes the draft content; an active version being served stays served.
- `discard_revision`: the served version becomes the content again and the workflow is active.

Design decisions:
- The content as it stands is kept as a copy before it is replaced, so either action can be reversed.
- Diagrams, lanes, stages and steps are matched by id: one that was deleted comes back with its id and code. A code is never
  given to another step.
- A BPMN diagram's drawing comes back with its rows. A step that stays although the copy does not hold it is no longer
  on the drawing.
- A step the copy does not hold is deleted with its links. Where such a step has links or comments, the person chooses.
  A restore may keep those steps (they are placed after the restored ones); discarding may not, because that would put
  content nobody approved into the active workflow.
- `apply_content` is also how publishing puts a project workflow's content into an organisation workflow, and how
  deriving puts a copy of a workflow into its proposal.
- A restore or discard is refused where it would remove a diagram another workflow calls. A call that can no longer be
  made is left out.
- A picture that is not among the workflow's attachments is replaced by its alternative text, and a source workflow
  that may not be used is cleared.

Dependencies: `actors`, `bpmn_write`, `calls`, `records`, `transitions`, `versions`; core `services.markdown_images`, `relationships`, `audit`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User
from app.modules.workflow_capture import actors, bpmn_write, calls, records, transitions, versions
from app.modules.workflow_capture._shared import RecordOwner, require_author
from app.modules.workflow_capture.constants import (
    NAME_MAX,
    STEP_ARTEFACT_TYPE,
    STEP_CODE_PREFIX,
    STEP_MANAGE_PERMISSION,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_MANAGE_PERMISSION,
)
from app.modules.workflow_capture.enums import LaneLabel, VersionEvent, WorkflowStatus
from app.modules.workflow_capture.errors import RuleError, StepsInUse, VersionConflict
from app.modules.workflow_capture.long_text import PICTURES
from app.modules.workflow_capture.models import (
    Workflow,
    WorkflowDiagram,
    WorkflowFlow,
    WorkflowLane,
    WorkflowStage,
    WorkflowStep,
    WorkflowVersion,
)
from app.services.audit import log_event
from app.services.markdown_images import carried_pictures
from app.services.relationships import delete_link, get_all_links
from app.services.sequences import generate_unique_code

LinkedSteps = Literal["delete", "keep"]


@dataclass
class _Applied:
    """What putting a copy back changed."""

    revived: int = 0
    removed: int = 0


def _locked(db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, row_version: int) -> Workflow:
    """The owner's workflow, locked, for someone who may change both it and its steps.

    Raises:
        RuleError: 404 if absent; 409 for a stale `row_version`.
        HTTPException: 403.
    """
    require_author(db, actor, owner, WORKFLOW_MANAGE_PERMISSION)
    require_author(db, actor, owner, STEP_MANAGE_PERMISSION)
    workflow = records.get_workflow(db, owner, workflow_id, lock=True)
    if workflow.row_version != row_version:
        raise VersionConflict()
    return workflow


def _live_steps(db: Session, workflow: Workflow) -> list[WorkflowStep]:
    return list(db.scalars(
        select(WorkflowStep).join(WorkflowDiagram, WorkflowDiagram.id == WorkflowStep.diagram_id)
        .where(WorkflowDiagram.workflow_id == workflow.id, WorkflowStep.removed_at.is_(None))
        .order_by(WorkflowStep.unique_code, WorkflowStep.id)
    ))


def linked_and_absent(db: Session, workflow: Workflow, content: dict[str, Any]) -> list[tuple[uuid.UUID, str]]:
    """The steps with links or comments that the copy does not hold."""
    held = {uuid.UUID(step["id"]) for diagram in content["diagrams"] for step in diagram["steps"]}
    return records.steps_in_use(db, [step for step in _live_steps(db, workflow) if step.id not in held])


def _free_name(name: str, taken: set[str]) -> str:
    """`name`, or `name` with a "(kept)" suffix when a restored diagram has it."""
    candidate, number = name, 1
    while candidate.lower() in taken:
        suffix = " (kept)" if number == 1 else f" (kept {number})"
        candidate, number = name[: NAME_MAX - len(suffix)] + suffix, number + 1
    return candidate


def _remove_step(db: Session, step: WorkflowStep) -> None:
    """Soft-deletes a step and removes its links, as deleting it does."""
    for link in get_all_links(db, STEP_ARTEFACT_TYPE, step.id, include_cross_project=True):
        delete_link(db, link)
    step.removed_at = datetime.now(UTC)
    step.row_version += 1


def _step_event(
    db: Session, owner: RecordOwner, actor: User, step: WorkflowStep, action: str, by: str = "version",
) -> None:
    log_event(
        db, entity_type=STEP_ARTEFACT_TYPE, entity_id=step.id, action=action, actor_id=actor.id,
        detail={"by": by}, **owner.place,
    )


def _set(record: Any, **values: Any) -> bool:
    """Assigns the values that differ; returns whether any did."""
    changed = False
    for name, value in values.items():
        if getattr(record, name) != value:
            setattr(record, name, value)
            changed = True
    return changed


def _new_code(db: Session, owner: RecordOwner, code: str | None) -> str:
    """The copy's code while no step has it, otherwise a new one."""
    if code and db.scalar(select(WorkflowStep.id).where(owner.holds(WorkflowStep), WorkflowStep.unique_code == code)) is None:
        return code
    return generate_unique_code(db, owner.code_owner, STEP_ARTEFACT_TYPE, STEP_CODE_PREFIX)


def _apply_fields(db: Session, owner: RecordOwner, actor: User, workflow: Workflow, content: dict[str, Any]) -> None:
    source_id = uuid.UUID(content["derived_from_workflow_id"]) if content["derived_from_workflow_id"] else None
    if source_id is not None and source_id != workflow.derived_from_workflow_id:
        source = db.get(Workflow, source_id)
        if source is None or source.id == workflow.id or not records.may_derive_from(db, owner, actor, source):
            source_id = None
    workflow.derived_from_workflow_id = source_id
    workflow.title = content["title"]
    workflow.purpose = carried_pictures(db, PICTURES, workflow.id, content["purpose"])
    workflow.description = carried_pictures(db, PICTURES, workflow.id, content["description"])
    workflow.perspective = content["perspective"]
    workflow.lane_label = content.get("lane_label", LaneLabel.NAME.value)
    workflow.default_failure_description = carried_pictures(
        db, PICTURES, workflow.id, content["default_failure_description"],
    )
    # The handler is a step, so it is set once the steps are in place.
    workflow.default_failure_step_id = None


def _publish_key(entry: dict[str, Any]) -> dict[str, uuid.UUID]:
    """The `publish_key` a copy holds for a record; none leaves the record's own."""
    return {"publish_key": uuid.UUID(entry["publish_key"])} if entry.get("publish_key") else {}


def _apply_calls(
    db: Session, owner: RecordOwner, actor: User, workflow: Workflow, content: dict[str, Any], by: str,
) -> None:
    """Makes each step call what the copy says, once every diagram of the copy exists. A call to a diagram that is gone,
    that is out of reach or that would now make a cycle is left out."""
    wanted = {
        uuid.UUID(step["id"]): (uuid.UUID(step["called_diagram_id"]) if step.get("called_diagram_id") else None, d["kind"])
        for d in content["diagrams"] for step in d["steps"]
    }
    if not wanted:
        return
    targets = {target for target, _ in wanted.values() if target is not None}
    existing = set(db.scalars(
        select(WorkflowDiagram.id).where(WorkflowDiagram.id.in_(targets)).order_by(WorkflowDiagram.id)
    )) if targets else set()
    steps = list(db.scalars(select(WorkflowStep).where(WorkflowStep.id.in_(wanted)).order_by(WorkflowStep.id)))
    changed: list[tuple[WorkflowStep, str]] = []
    for step in steps:
        target, kind = wanted[step.id]
        target = target if target in existing else None
        if step.called_diagram_id != target:
            step.called_diagram_id = target
            step.row_version += 1
            _step_event(db, owner, actor, step, "updated", by)
            changed.append((step, kind))
    db.flush()
    calls.drop_invalid(db, owner, changed)


def apply_content(
    db: Session, owner: RecordOwner, actor: User, workflow: Workflow, content: dict[str, Any], keep: set[uuid.UUID],
    *, by: str = "version",
) -> _Applied:
    """Makes the workflow's fields, diagrams, lanes, stages, steps and connections those of `content`, except that the
    steps in `keep` stay. The caller holds the workflow's lock.

    Args:
        by: What is putting the content there, for the steps' audit events: `version` (a step it creates is one brought
            back), `publish` or `derive` (it is new).
    """
    applied = _Applied()
    _apply_fields(db, owner, actor, workflow, content)
    current = records.diagrams_of(db, workflow.id, drawings=True)
    diagrams = {d.id: d for d in current}
    names = {d.id: d.name for d in current}
    ids = list(diagrams)
    steps = {
        s.id: s for s in db.scalars(
            select(WorkflowStep).where(WorkflowStep.diagram_id.in_(ids)).order_by(WorkflowStep.position, WorkflowStep.id)
        )
    }
    lanes = {
        lane.id: lane for lane in db.scalars(
            select(WorkflowLane).where(WorkflowLane.diagram_id.in_(ids)).order_by(WorkflowLane.position, WorkflowLane.id)
        )
    }
    # Only a service blueprint has stages, and a diagram's kind never becomes or stops being one.
    blueprint_ids = [d.id for d in current if records.is_blueprint(d)]
    stages = {
        stage.id: stage for stage in (db.scalars(
            select(WorkflowStage).where(WorkflowStage.diagram_id.in_(blueprint_ids))
            .order_by(WorkflowStage.position, WorkflowStage.id)
        ) if blueprint_ids else ())
    }
    for flow in db.scalars(select(WorkflowFlow).where(WorkflowFlow.diagram_id.in_(ids)).order_by(WorkflowFlow.id)):
        db.delete(flow)
    # Names are unique within the workflow, so every diagram gives its name up before any takes one.
    for diagram in current:
        diagram.name = f"~{diagram.id}"
    db.flush()

    # A record that is gone is not named again.
    named = actors.existing(db, owner, {
        (lane["actor_type"], uuid.UUID(lane["actor_id"]))
        for d in content["diagrams"] for lane in d["lanes"] if lane.get("actor_id")
    })
    had_actors = any(lane.actor_id is not None for lane in lanes.values())

    wanted = {uuid.UUID(d["id"]) for d in content["diagrams"]}
    kept_diagrams = {s.diagram_id for s in steps.values() if s.id in keep}
    # Calls from this workflow are replaced along with its content; another workflow's must be removed first.
    calls.require_not_called(
        db, actor, owner, [d.id for d in current if d.id not in wanted and d.id not in kept_diagrams],
        remedy="removing that diagram", within_workflow=workflow.id,
    )
    for diagram in current:
        if diagram.id in wanted or diagram.id in kept_diagrams:
            continue
        for step in [s for s in steps.values() if s.diagram_id == diagram.id]:
            if step.removed_at is None:
                applied.removed += 1
                _step_event(db, owner, actor, step, "deleted", by)
            records.forget_record(db, STEP_ARTEFACT_TYPE, step.id)
            del steps[step.id]
        db.delete(diagram)
        del diagrams[diagram.id]
    db.flush()

    taken: set[str] = set()
    held_steps: set[uuid.UUID] = set()
    held_lanes: set[uuid.UUID] = set()
    held_stages: set[uuid.UUID] = set()
    for position, entry in enumerate(content["diagrams"]):
        diagram_id = uuid.UUID(entry["id"])
        found = diagrams.get(diagram_id)
        values = {
            "name": entry["name"], "kind": entry["kind"], "position": position, "is_primary": entry["is_primary"],
            "diagram_xml": entry["diagram_xml"], **_publish_key(entry),
        }
        if found is None:
            found = WorkflowDiagram(id=diagram_id, workflow_id=workflow.id, **values)
            db.add(found)
            diagrams[diagram_id] = found
        else:
            _set(found, **values)
            found.row_version += 1
        taken.add(entry["name"].lower())
        db.flush()
        for lane_entry in entry["lanes"]:
            lane_id = uuid.UUID(lane_entry["id"])
            held_lanes.add(lane_id)
            lane_values = {key: lane_entry[key] for key in ("name", "kind", "area", "position")}
            lane_values["diagram_element_id"] = lane_entry["element_id"]
            ref = (
                (lane_entry["actor_type"], uuid.UUID(lane_entry["actor_id"])) if lane_entry.get("actor_id") else None
            )
            lane_values["actor_type"], lane_values["actor_id"] = ref if ref in named else (None, None)
            lane_values.update(_publish_key(lane_entry))
            lane = lanes.get(lane_id)
            if lane is None:
                db.add(WorkflowLane(id=lane_id, diagram_id=diagram_id, **lane_values))
            else:
                _set(lane, diagram_id=diagram_id, **lane_values)
        for stage_entry in entry["stages"]:
            stage_id = uuid.UUID(stage_entry["id"])
            held_stages.add(stage_id)
            stage_values = {key: stage_entry[key] for key in ("name", "position")} | _publish_key(stage_entry)
            stage = stages.get(stage_id)
            if stage is None:
                db.add(WorkflowStage(id=stage_id, diagram_id=diagram_id, **stage_values))
            else:
                _set(stage, diagram_id=diagram_id, **stage_values)
        db.flush()
        for step_entry in entry["steps"]:
            step_id = uuid.UUID(step_entry["id"])
            held_steps.add(step_id)
            step_values = {
                "name": step_entry["name"], "description": step_entry["description"],
                "step_type": step_entry["step_type"], "position": step_entry["position"],
                "lane_id": uuid.UUID(step_entry["lane_id"]) if step_entry["lane_id"] else None,
                "stage_id": uuid.UUID(step_entry["stage_id"]) if step_entry["stage_id"] else None,
                "diagram_element_id": step_entry["element_id"], **_publish_key(step_entry),
            }
            existing = steps.get(step_id)
            if existing is None:
                created = WorkflowStep(
                    id=step_id, diagram_id=diagram_id, **owner.columns,
                    unique_code=_new_code(db, owner, step_entry["code"]),
                    creator_id=uuid.UUID(step_entry["creator_id"]),
                    created_at=datetime.fromisoformat(step_entry["created_at"]), **step_values,
                )
                db.add(created)
                db.flush()
                applied.revived += 1
                _step_event(db, owner, actor, created, "restored" if by == "version" else "created", by)
                continue
            revived = existing.removed_at is not None
            changed = _set(existing, diagram_id=diagram_id, removed_at=None, **step_values)
            if changed:
                existing.row_version += 1
            if revived:
                applied.revived += 1
                _step_event(db, owner, actor, existing, "restored", by)
            elif changed:
                _step_event(db, owner, actor, existing, "updated", by)
        db.flush()

    for step in list(steps.values()):
        if step.id in held_steps or step.removed_at is not None or step.id in keep:
            continue
        applied.removed += 1
        _step_event(db, owner, actor, step, "deleted", by)
        _remove_step(db, step)

    # Diagrams the copy does not hold stay only for the steps kept in them, after the restored ones.
    extra = [d for d in current if d.id in kept_diagrams and d.id not in wanted]
    for offset, diagram in enumerate(extra):
        diagram.name = _free_name(names[diagram.id], taken)
        taken.add(diagram.name.lower())
        diagram.position = len(content["diagrams"]) + offset
        diagram.is_primary = False
        diagram.row_version += 1
        bpmn_write.start_drawing(diagram)
    held_counts = {uuid.UUID(d["id"]): len(d["steps"]) for d in content["diagrams"]}
    for diagram_id in diagrams:
        remaining = sorted(
            (s for s in steps.values() if s.diagram_id == diagram_id and s.id in keep),
            key=lambda s: (s.position, str(s.id)),
        )
        for offset, step in enumerate(remaining):
            step.position = held_counts.get(diagram_id, 0) + offset
            if step.id not in held_steps:
                step.diagram_element_id = None
    for lane in lanes.values():
        if lane.id not in held_lanes and lane.diagram_id in wanted and lane.diagram_id in diagrams:
            db.delete(lane)
    for stage in stages.values():
        if stage.id not in held_stages and stage.diagram_id in wanted and stage.diagram_id in diagrams:
            db.delete(stage)
    db.flush()
    if diagrams and not any(d.is_primary for d in diagrams.values()):
        min(diagrams.values(), key=lambda d: d.position).is_primary = True
    for entry in content["diagrams"]:
        for flow in entry["flows"]:
            db.add(WorkflowFlow(
                diagram_id=uuid.UUID(entry["id"]), source_step_id=uuid.UUID(flow["source_step_id"]),
                target_step_id=uuid.UUID(flow["target_step_id"]), flow_kind=flow["flow_kind"], label=flow["label"],
                diagram_element_id=flow["element_id"],
            ))
    db.flush()
    _apply_calls(db, owner, actor, workflow, content, by)
    handler = content["default_failure_step_id"]
    workflow.default_failure_step_id = uuid.UUID(handler) if handler and uuid.UUID(handler) in held_steps else None
    db.flush()
    if had_actors or named:
        actors.sync_links(db, owner, actor, workflow)
    return applied


def _event(db: Session, owner: RecordOwner, actor: User, workflow: Workflow, action: str, **detail: Any) -> None:
    log_event(
        db, entity_type=WORKFLOW_ARTEFACT_TYPE, entity_id=workflow.id, action=action, actor_id=actor.id,
        detail=detail, **owner.place,
    )


def restore_version(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, version_id: uuid.UUID, *, row_version: int,
    linked_steps: LinkedSteps | None = None,
) -> Workflow:
    """Makes a version's content the workflow's draft content. The caller commits.

    Args:
        linked_steps: What to do with steps that have links or comments and are not in the version.

    Raises:
        RuleError: 404 if the workflow or version is absent; 409 for a stale `row_version`.
        StepsInUse: Such steps exist and `linked_steps` was not given.
        DiagramCalled: A diagram that would go is called by another workflow.
        HTTPException: 403.
    """
    workflow = _locked(db, owner, actor, workflow_id, row_version)
    version = db.scalar(select(WorkflowVersion).where(
        WorkflowVersion.id == version_id, WorkflowVersion.workflow_id == workflow.id,
    ))
    if version is None:
        raise RuleError("Version not found.", 404)
    used = linked_and_absent(db, workflow, version.content)
    if used and linked_steps is None:
        raise StepsInUse(used, "Restore again, choosing whether to keep or delete them.")
    versions.keep(db, workflow, actor.id, VersionEvent.BEFORE_RESTORE)
    transitions.reopen_for_change(db, owner, actor, workflow)
    workflow.status = WorkflowStatus.DRAFT.value
    applied = apply_content(
        db, owner, actor, workflow, version.content, {i for i, _ in used} if linked_steps == "keep" else set(),
    )
    workflow.row_version += 1
    workflow.updated_at = datetime.now(UTC)
    _event(
        db, owner, actor, workflow, "version_restored", version_no=version.version_no, steps_revived=applied.revived,
        steps_removed=applied.removed,
    )
    db.flush()
    return workflow


def discard_revision(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, *, row_version: int,
    delete_links: bool = False,
) -> Workflow:
    """Returns a workflow being revised to the version still served, as active. The caller commits.

    Args:
        delete_links: Confirms the loss of the links of steps added or kept only by the revision.

    Raises:
        RuleError: 404 if absent; 409 for a stale `row_version` or when no revision is pending.
        StepsInUse: Steps of the revision have links or comments and `delete_links` is false.
        DiagramCalled: A diagram the revision added is called by another workflow.
        HTTPException: 403.
    """
    workflow = _locked(db, owner, actor, workflow_id, row_version)
    version = db.get(WorkflowVersion, workflow.active_version_id) if workflow.active_version_id else None
    if version is None:
        raise RuleError("This workflow has no revision to discard.", 409)
    if not delete_links:
        used = linked_and_absent(db, workflow, version.content)
        if used:
            raise StepsInUse(used, "Discard again, choosing to remove their links, to continue.")
    versions.keep(db, workflow, actor.id, VersionEvent.DISCARDED)
    applied = apply_content(db, owner, actor, workflow, version.content, set())
    workflow.status = WorkflowStatus.ACTIVE.value
    workflow.active_version_id = None
    workflow.review_editor_ids = []
    workflow.row_version += 1
    workflow.updated_at = datetime.now(UTC)
    _event(
        db, owner, actor, workflow, "revision_discarded", version_no=version.version_no,
        steps_revived=applied.revived, steps_removed=applied.removed,
    )
    db.flush()
    return workflow
