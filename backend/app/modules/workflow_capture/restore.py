"""
Module: modules.workflow_capture.restore

Putting a kept copy of a workflow back: restoring a version as a draft, and discarding a revision.

Responsibilities:
- `restore_version`: the copy becomes the draft content; an approved version being served stays served; an Approved workflow starts a revision first.
- `discard_revision`: the served version becomes the content again and the workflow is Approved.

Design decisions:
- The content as it stands is kept as a copy before it is replaced, so either action can be reversed.
- Lanes, areas, stages and steps are matched by id: one that was deleted comes back with its id and code. A code is never
  given to another step. A step's place in the outline, its saved drawing position and its call come back with it.
- A step the copy does not hold is deleted with its links. Where such a step has links or comments, the person chooses.
  A restore may keep those steps (they are placed after the restored ones); discarding may not, because that would put
  content nobody approved into the approved workflow.
- `apply_content` is also how publishing puts a project workflow's content into an organisation workflow.
- A call that can no longer be made (its target is gone, out of reach or would make a cycle) is left out.
- A picture that is not among the workflow's attachments is replaced by its alternative text, and a source workflow
  that may not be used is cleared.

Dependencies: `actors`, `calls`, `records`, `transitions`, `versions`; core `services.markdown_images`, `relationships`, `audit`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User
from app.modules.workflow_capture import actors, calls, records, transitions, versions, workflow_types
from app.modules.workflow_capture._shared import RecordOwner, require_author
from app.modules.workflow_capture.constants import (
    STEP_ARTEFACT_TYPE,
    STEP_CODE_PREFIX,
    STEP_MANAGE_PERMISSION,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_MANAGE_PERMISSION,
)
from app.modules.workflow_capture.enums import (
    BoundaryPosition,
    BoundarySymbol,
    ConnectionRouting,
    EventTrigger,
    FlowRole,
    LaneLabel,
    LineNames,
    VersionEvent,
    WorkflowStatus,
)
from app.modules.workflow_capture.errors import RuleError, StepsInUse, VersionConflict
from app.modules.workflow_capture.long_text import PICTURES
from app.modules.workflow_capture.models import (
    Workflow,
    WorkflowArea,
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
    #: The name of the copy's type when the owner's list has none like it, so the workflow was left with no type.
    type_cleared: str | None = None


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
        select(WorkflowStep).where(WorkflowStep.workflow_id == workflow.id, WorkflowStep.removed_at.is_(None))
        .order_by(WorkflowStep.unique_code, WorkflowStep.id)
    ))


def linked_and_absent(db: Session, workflow: Workflow, content: dict[str, Any]) -> list[tuple[uuid.UUID, str]]:
    """The steps with links or comments that the copy does not hold."""
    held = {uuid.UUID(step["id"]) for step in content["steps"]}
    return records.steps_in_use(db, [step for step in _live_steps(db, workflow) if step.id not in held])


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


def _apply_fields(
    db: Session, owner: RecordOwner, actor: User, workflow: Workflow, content: dict[str, Any],
) -> str | None:
    """Sets the workflow's own fields from `content`; returns the name of a type it could not carry."""
    workflow.title = content["title"]
    workflow.purpose = carried_pictures(db, PICTURES, workflow.id, content["purpose"])
    workflow.description = carried_pictures(db, PICTURES, workflow.id, content["description"])
    workflow.lane_label = content.get("lane_label", LaneLabel.NAME.value)
    workflow.line_names = content.get("line_names", LineNames.HEADER.value)
    workflow.connection_routing = content.get("connection_routing", ConnectionRouting.MERGE.value)
    workflow.boundary_symbol = content.get("boundary_symbol", BoundarySymbol.CROSS.value)
    workflow.boundary_position = content.get("boundary_position", BoundaryPosition.ON_EDGE.value)
    columns, cleared = workflow_types.resolve_content(db, owner, content, current=workflow)
    workflow.project_type_id, workflow.org_type_id = columns["project_type_id"], columns["org_type_id"]
    workflow.drawing_places = dict(content.get("drawing_places") or {})
    workflow.default_failure_description = carried_pictures(
        db, PICTURES, workflow.id, content["default_failure_description"],
    )
    # The handler is a step, so it is set once the steps are in place.
    workflow.default_failure_step_id = None
    return cleared


def _publish_key(entry: dict[str, Any]) -> dict[str, uuid.UUID]:
    """The `publish_key` a copy holds for a record; none leaves the record's own."""
    return {"publish_key": uuid.UUID(entry["publish_key"])} if entry.get("publish_key") else {}


def _apply_calls(
    db: Session, owner: RecordOwner, actor: User, content: dict[str, Any], by: str,
) -> None:
    """Makes each step call what the copy says, once every step of the copy exists. A call to a workflow that is gone,
    that is out of reach or that would now make a cycle is left out."""
    wanted = {
        uuid.UUID(step["id"]): uuid.UUID(step["called_workflow_id"]) if step.get("called_workflow_id") else None
        for step in content["steps"]
    }
    if not wanted:
        return
    targets = {target for target in wanted.values() if target is not None}
    existing = set(db.scalars(select(Workflow.id).where(Workflow.id.in_(targets)).order_by(Workflow.id))) if targets else set()
    steps = list(db.scalars(select(WorkflowStep).where(WorkflowStep.id.in_(wanted)).order_by(WorkflowStep.id)))
    changed: list[WorkflowStep] = []
    for step in steps:
        target = wanted[step.id]
        target = target if target in existing else None
        if step.called_workflow_id != target:
            step.called_workflow_id = target
            step.row_version += 1
            _step_event(db, owner, actor, step, "updated", by)
            changed.append(step)
    db.flush()
    calls.drop_invalid(db, owner, changed)


def apply_content(
    db: Session, owner: RecordOwner, actor: User, workflow: Workflow, content: dict[str, Any], keep: set[uuid.UUID],
    *, by: str = "version",
) -> _Applied:
    """Makes the workflow's fields, lanes, areas, stages, steps and connections those of `content`, except that the steps
    in `keep` stay. The caller holds the workflow's lock.

    Args:
        by: What is putting the content there, for the steps' audit events: `version` (a step it creates is one brought
            back), `publish` or `import` (it is new).
    """
    applied = _Applied()
    applied.type_cleared = _apply_fields(db, owner, actor, workflow, content)
    steps = {
        s.id: s for s in db.scalars(
            select(WorkflowStep).where(WorkflowStep.workflow_id == workflow.id).order_by(WorkflowStep.position, WorkflowStep.id)
        )
    }
    lanes = {
        lane.id: lane for lane in db.scalars(
            select(WorkflowLane).where(WorkflowLane.workflow_id == workflow.id).order_by(WorkflowLane.position, WorkflowLane.id)
        )
    }
    areas = {
        a.id: a for a in db.scalars(
            select(WorkflowArea).where(WorkflowArea.workflow_id == workflow.id).order_by(WorkflowArea.position, WorkflowArea.id)
        )
    }
    stages = {
        stage.id: stage for stage in db.scalars(
            select(WorkflowStage).where(WorkflowStage.workflow_id == workflow.id)
            .order_by(WorkflowStage.position, WorkflowStage.id)
        )
    }
    for flow in db.scalars(select(WorkflowFlow).where(WorkflowFlow.workflow_id == workflow.id).order_by(WorkflowFlow.id)):
        db.delete(flow)
    # Area names are unique within the workflow, so every area gives its name up before any takes one.
    for area in areas.values():
        area.name = f"~{area.id}"
    db.flush()

    # A record that is gone is not named again.
    named = actors.existing(db, owner, {
        (lane["actor_type"], uuid.UUID(lane["actor_id"])) for lane in content["lanes"] if lane.get("actor_id")
    })
    had_actors = any(lane.actor_id is not None for lane in lanes.values())

    held_areas = {uuid.UUID(a["id"]) for a in content["areas"]}
    for entry in content["areas"]:
        area_id = uuid.UUID(entry["id"])
        values = {
            "name": entry["name"], "position": entry["position"], "line_above": entry["line_above"],
            "line_label": entry["line_label"], **_publish_key(entry),
        }
        found = areas.get(area_id)
        if found is None:
            db.add(WorkflowArea(id=area_id, workflow_id=workflow.id, **values))
        else:
            _set(found, **values)
    held_stages = {uuid.UUID(stage["id"]) for stage in content["stages"]}
    for entry in content["stages"]:
        stage_id = uuid.UUID(entry["id"])
        stage_values = {key: entry[key] for key in ("name", "position")} | _publish_key(entry)
        existing_stage = stages.get(stage_id)
        if existing_stage is None:
            db.add(WorkflowStage(id=stage_id, workflow_id=workflow.id, **stage_values))
        else:
            _set(existing_stage, **stage_values)
    held_lanes = {uuid.UUID(lane["id"]) for lane in content["lanes"]}
    for entry in content["lanes"]:
        lane_id = uuid.UUID(entry["id"])
        ref = (entry["actor_type"], uuid.UUID(entry["actor_id"])) if entry.get("actor_id") else None
        lane_values: dict[str, Any] = {
            "name": entry["name"], "kind": entry["kind"], "position": entry["position"], "pool_id": None,
            "area_id": uuid.UUID(entry["area_id"]) if entry.get("area_id") else None, **_publish_key(entry),
        }
        lane_values["actor_type"], lane_values["actor_id"] = ref if ref in named else (None, None)
        lane = lanes.get(lane_id)
        if lane is None:
            db.add(WorkflowLane(id=lane_id, workflow_id=workflow.id, **lane_values))
        else:
            _set(lane, **lane_values)
    db.flush()
    pools = {entry["id"]: entry.get("pool_id") for entry in content["lanes"]}
    for lane in db.scalars(select(WorkflowLane).where(WorkflowLane.id.in_(held_lanes)).order_by(WorkflowLane.id)):
        pool = pools[str(lane.id)]
        lane.pool_id = uuid.UUID(pool) if pool else None

    held_steps: set[uuid.UUID] = set()
    for entry in content["steps"]:
        step_id = uuid.UUID(entry["id"])
        held_steps.add(step_id)
        step_values = {
            "name": entry["name"], "description": entry["description"], "step_type": entry["step_type"],
            "flow_role": entry.get("flow_role", FlowRole.AUTOMATIC.value),
            "trigger": entry.get("trigger", EventTrigger.NONE.value), "trigger_detail": entry.get("trigger_detail", ""),
            "position": entry["position"], "parent_step_id": None,
            "lane_id": uuid.UUID(entry["lane_id"]) if entry["lane_id"] else None,
            "stage_id": uuid.UUID(entry["stage_id"]) if entry["stage_id"] else None,
            "bpmn_x": entry.get("bpmn_x"), "bpmn_y": entry.get("bpmn_y"), **_publish_key(entry),
        }
        existing = steps.get(step_id)
        if existing is None:
            created = WorkflowStep(
                id=step_id, workflow_id=workflow.id, **owner.columns, unique_code=_new_code(db, owner, entry["code"]),
                creator_id=uuid.UUID(entry["creator_id"]), created_at=datetime.fromisoformat(entry["created_at"]),
                **step_values,
            )
            db.add(created)
            db.flush()
            applied.revived += 1
            _step_event(db, owner, actor, created, "restored" if by == "version" else "created", by)
            continue
        revived = existing.removed_at is not None
        changed = _set(existing, removed_at=None, **{k: v for k, v in step_values.items() if k != "parent_step_id"})
        if changed:
            existing.row_version += 1
        if revived:
            applied.revived += 1
            _step_event(db, owner, actor, existing, "restored", by)
        elif changed:
            _step_event(db, owner, actor, existing, "updated", by)
    db.flush()
    for entry in content["steps"]:
        step = steps.get(uuid.UUID(entry["id"])) or db.get(WorkflowStep, uuid.UUID(entry["id"]))
        assert step is not None
        step.parent_step_id = uuid.UUID(entry["parent_id"]) if entry.get("parent_id") else None
    db.flush()

    for step in list(steps.values()):
        if step.id in held_steps or step.removed_at is not None or step.id in keep:
            continue
        applied.removed += 1
        _step_event(db, owner, actor, step, "deleted", by)
        _remove_step(db, step)
    # The steps kept although the copy lacks them follow the restored top level, in the order they had.
    top = sum(1 for entry in content["steps"] if not entry.get("parent_id"))
    kept = (s for s in steps.values() if s.id in keep and s.id not in held_steps)
    for offset, step in enumerate(sorted(kept, key=lambda s: (s.position, str(s.id)))):
        step.parent_step_id = None
        step.position = top + offset
    for lane in lanes.values():
        if lane.id not in held_lanes:
            db.delete(lane)
    for stage in stages.values():
        if stage.id not in held_stages:
            db.delete(stage)
    db.flush()
    for area in areas.values():
        if area.id not in held_areas:
            db.delete(area)
    db.flush()
    for flow in content["flows"]:
        db.add(WorkflowFlow(
            workflow_id=workflow.id, source_step_id=uuid.UUID(flow["source_step_id"]),
            target_step_id=uuid.UUID(flow["target_step_id"]), flow_kind=flow["flow_kind"], label=flow["label"],
        ))
    db.flush()
    _apply_calls(db, owner, actor, content, by)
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
    transitions.revise(db, owner, actor, workflow)
    transitions.begin_change(db, owner, actor, workflow)
    workflow.status = WorkflowStatus.DRAFT.value
    applied = apply_content(
        db, owner, actor, workflow, version.content, {i for i, _ in used} if linked_steps == "keep" else set(),
    )
    workflow.row_version += 1
    workflow.updated_at = datetime.now(UTC)
    _event(
        db, owner, actor, workflow, "version_restored", version_no=version.version_no, steps_revived=applied.revived,
        steps_removed=applied.removed, type_cleared=applied.type_cleared,
    )
    db.flush()
    return workflow


def discard_revision(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, *, row_version: int,
    delete_links: bool = False,
) -> Workflow:
    """Returns a workflow being revised to the version still served, as Approved. The caller commits.

    Args:
        delete_links: Confirms the loss of the links of steps added or kept only by the revision.

    Raises:
        RuleError: 404 if absent; 409 for a stale `row_version` or when no revision is pending.
        StepsInUse: Steps of the revision have links or comments and `delete_links` is false.
        HTTPException: 403.
    """
    workflow = _locked(db, owner, actor, workflow_id, row_version)
    version = db.get(WorkflowVersion, workflow.approved_version_id) if workflow.approved_version_id else None
    if version is None:
        raise RuleError("This workflow has no revision to discard.", 409)
    if not delete_links:
        used = linked_and_absent(db, workflow, version.content)
        if used:
            raise StepsInUse(used, "Discard again, choosing to remove their links, to continue.")
    versions.keep(db, workflow, actor.id, VersionEvent.DISCARDED)
    applied = apply_content(db, owner, actor, workflow, version.content, set())
    workflow.status = WorkflowStatus.APPROVED.value
    workflow.approved_version_id = None
    workflow.review_editor_ids = []
    workflow.row_version += 1
    workflow.updated_at = datetime.now(UTC)
    _event(
        db, owner, actor, workflow, "revision_discarded", version_no=version.version_no,
        steps_revived=applied.revived, steps_removed=applied.removed,
    )
    db.flush()
    return workflow
