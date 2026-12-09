"""
Module: modules.workflow_capture.blueprint_save

Saving a service blueprint: making the diagram's lanes, stages, steps and connections those the grid editor holds.

Responsibilities: `save_blueprint`, which checks the whole content and applies the differences in one transaction.

Design decisions:
- One save for the whole grid, so an automatic save and a manual one are the same request and a set of related changes
  (a lane removed and its steps moved) never half applies.
- A record is matched by id within this diagram only. Any other `ref` makes a new record, whose id the answer gives
  back, so the editor carries on with it. A deleted step named again returns with its code and comments.
- Moving a step changes only where it is: its code, links and comments stay.
- A step left out of the content is not silently lost: where it has links or comments the caller says whether to
  delete it with its links, or keep it off the grid (integrity: a recorded link is evidence that must not disappear as a
  side effect of tidying a diagram).
- A save that changes nothing writes nothing, so an automatic save never starts a revision of an active workflow by
  itself.
- Audit events hold ids, counts and field names, never the words.

Dependencies: `actors`, `records`, `transitions`, `errors`; core `services.relationships`, `sequences`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol, TypeVar

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User
from app.modules.workflow_capture import actors, calls, records, transitions
from app.modules.workflow_capture._shared import RecordOwner
from app.modules.workflow_capture.constants import STEP_ARTEFACT_TYPE, STEP_CODE_PREFIX
from app.modules.workflow_capture.enums import DiagramKind, FlowKind, LaneKind, StepType
from app.modules.workflow_capture.errors import RuleError, StepsInUse
from app.modules.workflow_capture.models import (
    Workflow,
    WorkflowDiagram,
    WorkflowFlow,
    WorkflowLane,
    WorkflowStage,
    WorkflowStep,
)
from app.modules.workflow_capture.schemas import BlueprintSave, BlueprintStepIn
from app.services.relationships import delete_link, get_links_touching_many
from app.services.sequences import generate_unique_code


class _Referenced(Protocol):
    ref: str


class _Row(Protocol):
    id: uuid.UUID


_Item = TypeVar("_Item", bound=_Referenced)
_Stored = TypeVar("_Stored", bound=_Row)


@dataclass
class _Rows:
    """The diagram's rows as they stand, deleted steps included."""

    lanes: list[WorkflowLane]
    stages: list[WorkflowStage]
    steps: list[WorkflowStep]
    flows: list[WorkflowFlow]


@dataclass
class _Changes:
    """What a save did to the steps, for the permission check and the audit."""

    created: int = 0
    revived: int = 0
    changed: dict[uuid.UUID, list[str]] = field(default_factory=dict)
    removed: list[WorkflowStep] = field(default_factory=list)
    kept: list[WorkflowStep] = field(default_factory=list)


def _rows(db: Session, diagram: WorkflowDiagram) -> _Rows:
    return _Rows(
        lanes=list(db.scalars(
            select(WorkflowLane).where(WorkflowLane.diagram_id == diagram.id)
            .order_by(WorkflowLane.position, WorkflowLane.created_at, WorkflowLane.id)
        )),
        stages=records.stages_of_diagram(db, diagram.id),
        steps=list(db.scalars(
            select(WorkflowStep).where(WorkflowStep.diagram_id == diagram.id)
            .order_by(WorkflowStep.position, WorkflowStep.created_at, WorkflowStep.id)
        )),
        flows=list(db.scalars(
            select(WorkflowFlow).where(WorkflowFlow.diagram_id == diagram.id)
            .order_by(WorkflowFlow.created_at, WorkflowFlow.id)
        )),
    )


def _by_ref(items: Sequence[_Item], rows: Sequence[_Stored]) -> dict[str, _Stored]:
    """`{ref: row}` of the items that name a row of the diagram."""
    held = {str(row.id): row for row in rows}
    return {item.ref: held[item.ref] for item in items if item.ref in held}


def _check(payload: BlueprintSave) -> None:
    """Rejects content that does not hang together.

    Raises:
        RuleError: 400 for a repeated reference, a blank name or a reference to something the content does not hold.
    """
    for refs in (
        [lane.ref for lane in payload.lanes], [stage.ref for stage in payload.stages],
        [step.ref for step in payload.steps], [flow.ref for flow in payload.flows],
    ):
        if len(set(refs)) != len(refs):
            raise RuleError("The same item appears twice.", 400)
    names = [
        *(lane.name for lane in payload.lanes), *(stage.name for stage in payload.stages),
        *(step.name for step in payload.steps),
    ]
    if not all(name.strip() for name in names):
        raise RuleError("A name is required.", 400)
    lanes = {lane.ref for lane in payload.lanes}
    stages = {stage.ref for stage in payload.stages}
    steps = {step.ref for step in payload.steps}
    for step in payload.steps:
        if step.lane_ref not in (None, *lanes) or step.stage_ref not in (None, *stages):
            raise RuleError("A step names a lane or stage the blueprint does not have.", 400)
    for flow in payload.flows:
        if flow.source_ref not in steps or flow.target_ref not in steps:
            raise RuleError("Both ends of a flow must be steps of the same diagram.", 400)


def _step_changes(
    step: WorkflowStep, item: BlueprintStepIn, lane_id: uuid.UUID | str | None, stage_id: uuid.UUID | str | None,
    position: int,
) -> list[str]:
    """The names of a step's fields the content changes. An id still to be created is a `str`, so it always differs."""
    wanted: dict[str, Any] = {
        "name": item.name.strip(), "description": item.description, "lane_id": lane_id, "stage_id": stage_id,
        "position": position,
    }
    return [name for name, value in wanted.items() if getattr(step, name) != value]


def save_blueprint(
    db: Session, owner: RecordOwner, actor: User, workflow_id: uuid.UUID, diagram_id: uuid.UUID, payload: BlueprintSave,
    *, require_step_author: Callable[[], None],
) -> dict[str, uuid.UUID]:
    """Makes a service blueprint hold the given content. The caller commits.

    Args:
        require_step_author: Called, before anything is written, when the save would change any step.

    Returns:
        `{ref: id}` of the records created.

    Raises:
        RuleError: 404 if absent; 409 for a stale `row_version`; 400 for a diagram of another kind or content that does
            not hang together.
        StepsInUse: Steps with links or comments would go and `linked_steps` was not given.
        HTTPException: 403.
    """
    workflow, diagram = records.open_diagram(db, owner, workflow_id, diagram_id)
    if not records.is_blueprint(diagram):
        raise RuleError("Only a service blueprint has a grid.", 400)
    records.check_version(diagram, payload.row_version)
    _check(payload)
    rows = _rows(db, diagram)
    lanes = _by_ref(payload.lanes, rows.lanes)
    stages = _by_ref(payload.stages, rows.stages)
    steps = _by_ref(payload.steps, rows.steps)
    flows = _by_ref(payload.flows, rows.flows)

    # Lanes are held by area, in the order given within each.
    ordered_lanes = sorted(payload.lanes, key=lambda lane: records.AREA_ORDER[lane.area.value])
    live = [step for step in rows.steps if step.removed_at is None]
    gone = [step for step in live if str(step.id) not in steps]
    used = records.steps_in_use(db, gone)
    if used and payload.linked_steps is None:
        raise StepsInUse(used, "Save again, choosing whether to keep or delete them.")
    used_ids = {step_id for step_id, _ in used}
    kept = [step for step in gone if step.id in used_ids and payload.linked_steps == "keep"]
    removed = [step for step in gone if step not in kept]

    def place(ref: str | None, held: dict[str, Any]) -> uuid.UUID | str | None:
        if ref is None:
            return None
        return held[ref].id if ref in held else ref

    steps_differ = bool(gone) or any(
        item.ref not in steps or steps[item.ref].removed_at is not None
        or _step_changes(
            steps[item.ref], item, place(item.lane_ref, lanes), place(item.stage_ref, stages), position,
        )
        for position, item in enumerate(payload.steps)
    )
    lanes_differ = len(lanes) != len(rows.lanes) or len(lanes) != len(payload.lanes) or any(
        (lanes[item.ref].name, lanes[item.ref].area, lanes[item.ref].position) != (item.name.strip(), item.area.value, position)
        for position, item in enumerate(ordered_lanes)
    )
    stages_differ = len(stages) != len(rows.stages) or len(stages) != len(payload.stages) or any(
        (stages[item.ref].name, stages[item.ref].position) != (item.name.strip(), position)
        for position, item in enumerate(payload.stages)
    )
    flows_differ = len(flows) != len(rows.flows) or len(flows) != len(payload.flows) or any(
        item.source_ref not in steps or item.target_ref not in steps
        or (
            flows[item.ref].source_step_id, flows[item.ref].target_step_id, flows[item.ref].flow_kind,
            flows[item.ref].label,
        ) != (steps[item.source_ref].id, steps[item.target_ref].id, item.flow_kind.value, item.label.strip())
        for item in payload.flows
    )
    if not (steps_differ or lanes_differ or stages_differ or flows_differ):
        return {}
    if steps_differ:
        require_step_author()
    transitions.reopen_for_change(db, owner, actor, workflow)

    ids: dict[str, uuid.UUID] = {}
    lane_ids = _apply_lanes(db, diagram, ordered_lanes, lanes, ids)
    stage_ids = _apply_stages(db, diagram, payload, stages, ids)
    changes = _apply_steps(db, owner, actor, diagram, payload, steps, lane_ids, stage_ids, ids)
    changes.removed, changes.kept = removed, kept
    step_ids = {item.ref: ids[item.ref] if item.ref in ids else steps[item.ref].id for item in payload.steps}
    _take_away(db, owner, actor, workflow, changes, offset=len(payload.steps))
    connections = _apply_flows(db, diagram, payload, flows, rows.flows, step_ids, ids)

    # Rows go only once no step refers to them.
    gone_lanes = [lane for lane in rows.lanes if str(lane.id) not in lanes]
    dropped_actor = any(lane.actor_id is not None for lane in gone_lanes)
    for lane in gone_lanes:
        db.delete(lane)
    for stage in rows.stages:
        if str(stage.id) not in stages:
            db.delete(stage)
    records.touch_diagram(workflow, diagram)
    records.audit_workflow(
        db, workflow, "diagram_drawn", actor, owner, diagram_id=str(diagram.id),
        steps_added=changes.created + changes.revived, steps_removed=len(removed),
        steps_changed=len(changes.changed) + len(kept), connections_changed=connections,
        lanes_changed=int(lanes_differ), stages_changed=int(stages_differ),
    )
    db.flush()
    if dropped_actor:
        actors.sync_links(db, owner, actor, workflow)
    return ids


def _apply_lanes(
    db: Session, diagram: WorkflowDiagram, ordered: Sequence[Any], held: dict[str, WorkflowLane],
    ids: dict[str, uuid.UUID],
) -> dict[str, uuid.UUID]:
    """Creates and updates the lanes and returns `{ref: id}` of all of them."""
    out: dict[str, uuid.UUID] = {}
    for position, item in enumerate(ordered):
        lane = held.get(item.ref)
        if lane is None:
            lane = WorkflowLane(diagram_id=diagram.id, kind=LaneKind.LANE.value)
            db.add(lane)
        lane.name, lane.area, lane.position = item.name.strip(), item.area.value, position
        db.flush()
        out[item.ref] = lane.id
        if item.ref not in held:
            ids[item.ref] = lane.id
    return out


def _apply_stages(
    db: Session, diagram: WorkflowDiagram, payload: BlueprintSave, held: dict[str, WorkflowStage],
    ids: dict[str, uuid.UUID],
) -> dict[str, uuid.UUID]:
    """Creates and updates the stages and returns `{ref: id}` of all of them."""
    out: dict[str, uuid.UUID] = {}
    for position, item in enumerate(payload.stages):
        stage = held.get(item.ref)
        if stage is None:
            stage = WorkflowStage(diagram_id=diagram.id)
            db.add(stage)
        stage.name, stage.position = item.name.strip(), position
        db.flush()
        out[item.ref] = stage.id
        if item.ref not in held:
            ids[item.ref] = stage.id
    return out


def _apply_steps(
    db: Session, owner: RecordOwner, actor: User, diagram: WorkflowDiagram, payload: BlueprintSave,
    held: dict[str, WorkflowStep], lane_ids: dict[str, uuid.UUID], stage_ids: dict[str, uuid.UUID],
    ids: dict[str, uuid.UUID],
) -> _Changes:
    """Creates, revives and updates the steps the content holds."""
    changes = _Changes()
    for position, item in enumerate(payload.steps):
        lane_id = lane_ids[item.lane_ref] if item.lane_ref else None
        stage_id = stage_ids[item.stage_ref] if item.stage_ref else None
        step = held.get(item.ref)
        if step is None:
            step = WorkflowStep(
                diagram_id=diagram.id, **owner.columns,
                unique_code=generate_unique_code(db, owner.code_owner, STEP_ARTEFACT_TYPE, STEP_CODE_PREFIX),
                name=item.name.strip(), description=item.description, step_type=StepType.BLUEPRINT_STEP.value,
                position=position, lane_id=lane_id, stage_id=stage_id, creator_id=actor.id,
            )
            db.add(step)
            db.flush()
            ids[item.ref] = step.id
            changes.created += 1
            records.audit_step(
                db, step, "created", actor, owner, workflow_id=str(diagram.workflow_id), diagram_id=str(diagram.id),
            )
            continue
        fields = _step_changes(step, item, lane_id, stage_id, position)
        revived = step.removed_at is not None
        if not fields and not revived:
            continue
        step.name, step.description = item.name.strip(), item.description
        step.lane_id, step.stage_id, step.position = lane_id, stage_id, position
        step.removed_at = None
        step.row_version += 1
        if revived:
            # The call it still names may no longer be allowed.
            calls.drop_invalid(db, owner, [(step, DiagramKind.SERVICE_BLUEPRINT.value)])
            changes.revived += 1
            records.audit_step(db, step, "restored", actor, owner)
        else:
            changes.changed[step.id] = fields
            records.audit_step(db, step, "updated", actor, owner, fields=sorted(fields))
    return changes


def _take_away(
    db: Session, owner: RecordOwner, actor: User, workflow: Workflow, changes: _Changes, *, offset: int,
) -> None:
    """Deletes the steps the person chose to delete, with their links, and takes those kept off the grid."""
    for link in get_links_touching_many(db, {STEP_ARTEFACT_TYPE: [step.id for step in changes.removed]}):
        delete_link(db, link)
    for step in changes.removed:
        step.removed_at = datetime.now(UTC)
        step.row_version += 1
        records.audit_step(db, step, "deleted", actor, owner)
    records.forget_handler(workflow, [step.id for step in changes.removed])
    for number, step in enumerate(changes.kept):
        step.lane_id, step.stage_id, step.position = None, None, offset + number
        step.row_version += 1
        records.audit_step(db, step, "updated", actor, owner, fields=["lane_id", "stage_id"])
    db.flush()


def _apply_flows(
    db: Session, diagram: WorkflowDiagram, payload: BlueprintSave, held: dict[str, WorkflowFlow],
    rows: Sequence[WorkflowFlow], step_ids: dict[str, uuid.UUID], ids: dict[str, uuid.UUID],
) -> int:
    """Makes the connections those of the content and returns how many changed. A connection of a step kept off the grid
    goes with the rest the content leaves out.

    Raises:
        RuleError: 400 for a failure path the step types do not allow.
    """
    named = {str(flow.id) for flow in held.values()}
    count = 0
    for flow in rows:
        if str(flow.id) not in named:
            db.delete(flow)
            count += 1
    live = {
        step.id: step for step in db.scalars(
            select(WorkflowStep).where(WorkflowStep.diagram_id == diagram.id, WorkflowStep.removed_at.is_(None))
            .order_by(WorkflowStep.id)
        )
    }
    for item in payload.flows:
        values = (step_ids[item.source_ref], step_ids[item.target_ref], item.flow_kind.value, item.label.strip())
        found = held.get(item.ref)
        if found is not None and (found.source_step_id, found.target_step_id, found.flow_kind, found.label) == values:
            continue
        if item.flow_kind == FlowKind.FAILURE:
            problem = records.failure_flow_problem(live[values[0]], live[values[1]])
            if problem is not None:
                raise RuleError(problem, 400)
        if found is None:
            found = WorkflowFlow(diagram_id=diagram.id)
            db.add(found)
        found.source_step_id, found.target_step_id, found.flow_kind, found.label = values
        db.flush()
        if item.ref not in held:
            ids[item.ref] = found.id
        count += 1
    return count
