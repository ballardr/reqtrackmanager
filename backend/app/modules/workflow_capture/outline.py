"""
Module: modules.workflow_capture.outline

What a workflow's one set of steps means once its outline is read: where each step sits, how the steps connect and where
each process starts and ends.

Responsibilities:
- `resolve`: from steps, lanes and explicit connections, the order of the outline, each step's number, effective pool,
  lane, area and stage, the connections the outline implies, and each process's start and end.
- `activity`: whether a step is an activity (may have a failure path) given its type, its call and its children.

Design decisions:
- A pure function of plain values with string ids, so the same rules run on stored rows, on a kept version and on the
  cases shared with the browser (`frontend/src/modules/workflow_capture/outlineCases.json`).
- Effective values are never stored. A step's own pool or lane and stage win; otherwise the previous sibling's effective
  value, otherwise the parent's. A child starts from its parent's value, and the step after a parent's group continues from
  the parent's previous sibling, so a child's lane never leaks out of its group.
- A step's number is its place in the outline (`1`, `1.1`, `1.2`, `2`): its one-based index among its siblings, after its
  parent's number. It is derived on every read and never stored, so it follows a step that moves; the step's code stays
  its stable name. Every step counts, including one outside the flow.
- A step stores one place that may name a pool or a lane. A lane sets its pool; a pool alone leaves no lane.
- An implied connection joins two consecutive siblings unless the first is an event whose role ends the flow or has an
  explicit outgoing sequence connection, or the second is an event whose role starts the flow or the target of an explicit
  sequence connection. It is a sequence connection inside
  one pool and a message connection across pools. An annotation or a data object takes no part in the flow, so the siblings
  on either side of it are consecutive.
- A process is the steps of one parent in one effective pool. Its first step is entered from an automatic start and its
  last step leaves to an automatic end, unless an event drawn as a start or an end stands there.
- An event is one step type; `event_looks` derives how it is drawn. An event nothing enters (a sequence or failure
  connection, stored or implied) is a start when its role starts the flow or it is automatic and the first step of its
  process; an event that leads nowhere is an end when its role ends the flow or it is automatic and the last step of its
  process; any other event is intermediate. A connection always wins over a role, so none is refused because of one.

Dependencies: this module's enums.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from app.modules.workflow_capture.enums import DrawnEvent, FlowKind, FlowRole, LaneKind, StepType

#: Step types that take no part in the flow.
OUTSIDE_THE_FLOW = frozenset({StepType.ANNOTATION.value, StepType.DATA_OBJECT.value})
#: The types of step that are tasks.
TASKS = frozenset({
    StepType.TASK.value, StepType.USER_TASK.value, StepType.SERVICE_TASK.value, StepType.MANUAL_TASK.value,
    StepType.SEND_TASK.value, StepType.RECEIVE_TASK.value, StepType.SCRIPT_TASK.value,
    StepType.BUSINESS_RULE_TASK.value,
})
#: Container variants: a step of one of these types with children.
CONTAINERS = frozenset({StepType.TRANSACTION.value, StepType.ADHOC_SUB_PROCESS.value})
GATEWAYS = frozenset({
    StepType.EXCLUSIVE_GATEWAY.value, StepType.PARALLEL_GATEWAY.value, StepType.INCLUSIVE_GATEWAY.value,
    StepType.EVENT_BASED_GATEWAY.value, StepType.COMPLEX_GATEWAY.value,
})
#: Gateways that split a path into alternatives or branches, whose outgoing connections should say which is which.
BRANCHING = frozenset({StepType.EXCLUSIVE_GATEWAY.value, StepType.INCLUSIVE_GATEWAY.value})


@dataclass(frozen=True)
class StepIn:
    """A step as the resolution reads it.

    Attributes:
        id: Identity.
        parent_id: The step it is a child of, or `None`.
        position: Order among its siblings.
        step_type: A `StepType` value.
        place_id: The pool or lane the step sets itself in, or `None` to continue.
        stage_id: The stage the step sets itself in, or `None` to continue.
        calls: Whether the step calls a workflow.
        flow_role: A `FlowRole` value; read for an event only.
    """

    id: str
    parent_id: str | None
    position: int
    step_type: str
    place_id: str | None = None
    stage_id: str | None = None
    calls: bool = False
    flow_role: str = FlowRole.AUTOMATIC.value


@dataclass(frozen=True)
class LaneIn:
    """A pool or a lane as the resolution reads it."""

    id: str
    kind: str
    pool_id: str | None = None
    area_id: str | None = None


@dataclass(frozen=True)
class FlowIn:
    """An explicit connection as the resolution reads it."""

    source_id: str
    target_id: str
    kind: str


@dataclass(frozen=True)
class Effective:
    """Where a step sits once the outline is read.

    Attributes:
        pool_id: The pool, or `None` for a step in no pool.
        lane_id: The lane, or `None`.
        area_id: The area of the lane, or `None`.
        stage_id: The stage, or `None`.
        depth: How many parents the step has.
    """

    pool_id: str | None
    lane_id: str | None
    area_id: str | None
    stage_id: str | None
    depth: int


@dataclass(frozen=True)
class Implied:
    """A connection the outline implies: `kind` is `sequence` or `message`."""

    source_id: str
    target_id: str
    kind: str


@dataclass(frozen=True)
class Process:
    """The steps of one parent in one effective pool, in outline order.

    Attributes:
        parent_id: The container whose steps these are, or `None` for the top level.
        pool_id: The pool, or `None` for steps in no pool.
        step_ids: The steps that take part in the flow, in outline order.
    """

    parent_id: str | None
    pool_id: str | None
    step_ids: tuple[str, ...]


@dataclass
class Resolved:
    """The outline read.

    Attributes:
        order: Every step id in outline order (a parent before its children).
        numbers: Each step's number in the outline, such as `2.1`.
        effective: Each step's effective place.
        implied: The connections the outline implies, in outline order.
        processes: Each process.
        containers: The ids of steps that have children.
        event_looks: Each event's `DrawnEvent` value; a step that is not an event has none.
    """

    order: list[str] = field(default_factory=list)
    numbers: dict[str, str] = field(default_factory=dict)
    effective: dict[str, Effective] = field(default_factory=dict)
    implied: list[Implied] = field(default_factory=list)
    processes: list[Process] = field(default_factory=list)
    containers: frozenset[str] = frozenset()
    event_looks: dict[str, str] = field(default_factory=dict)


def activity(step_type: str, *, calls: bool = False, has_children: bool = False) -> bool:
    """Whether a step is an activity, so it may have a failure path: a task, a transaction or ad-hoc sub-process, a step
    that calls a workflow, or a step with children."""
    return step_type in TASKS or step_type in CONTAINERS or calls or has_children


def derived_type(
    step_type: str, *, calls: bool = False, has_children: bool = False, event_look: str | None = None,
) -> str:
    """The BPMN type a step is drawn and exported as: `call_activity` for a step that calls a workflow, `sub_process` for a
    task with children, `start_event`, `intermediate_event` or `end_event` for an event (from `event_look`, intermediate
    when it is not given) and otherwise its own type (a transaction or ad-hoc sub-process keeps its variant)."""
    if step_type == StepType.EVENT.value:
        return f"{event_look or DrawnEvent.INTERMEDIATE.value}_event"
    if calls:
        return "call_activity"
    if has_children and step_type in TASKS:
        return "sub_process"
    return step_type


def _place(place_id: str | None, lanes: dict[str, LaneIn]) -> tuple[str | None, str | None]:
    """`(pool, lane)` of a place a step sets itself in; a place that does not exist is none."""
    lane = lanes.get(place_id) if place_id else None
    if lane is None:
        return None, None
    if lane.kind == LaneKind.POOL.value:
        return lane.id, None
    return lane.pool_id, lane.id


def resolve(steps: Iterable[StepIn], lanes: Iterable[LaneIn], flows: Iterable[FlowIn]) -> Resolved:
    """Reads the outline.

    Args:
        steps: The live steps of one workflow, in any order.
        lanes: Its pools and lanes.
        flows: Its explicit connections.

    Returns:
        The order, effective places, implied connections and processes. A step whose parent is missing is read as a
        top-level step, and a cycle of parents is cut where it closes.
    """
    lane_by_id = {lane.id: lane for lane in lanes}
    by_id = {step.id: step for step in steps}
    parent_of = _parents(by_id)
    children: dict[str | None, list[StepIn]] = {}
    for step in by_id.values():
        children.setdefault(parent_of[step.id], []).append(step)
    for group in children.values():
        group.sort(key=lambda s: (s.position, s.id))

    result = Resolved(containers=frozenset(i for i in children if i is not None))
    flows = list(flows)
    explicit = [f for f in flows if f.kind == FlowKind.SEQUENCE.value]
    leaves = {f.source_id for f in explicit}
    entered = {f.target_id for f in explicit}
    events = {s.id for s in by_id.values() if s.step_type == StepType.EVENT.value}

    def walk(parent: str | None, inherited: tuple[str | None, str | None, str | None], depth: int, prefix: str) -> None:
        previous = inherited
        taking_part: list[StepIn] = []
        for index, step in enumerate(children.get(parent, []), start=1):
            number = f"{prefix}{index}"
            result.numbers[step.id] = number
            pool, lane = _place(step.place_id, lane_by_id) if step.place_id else (previous[0], previous[1])
            stage = step.stage_id if step.stage_id is not None else previous[2]
            area = lane_by_id[lane].area_id if lane in lane_by_id else None
            result.effective[step.id] = Effective(pool, lane, area, stage, depth)
            previous = (pool, lane, stage)
            result.order.append(step.id)
            if step.step_type not in OUTSIDE_THE_FLOW:
                taking_part.append(step)
            if step.id in children:
                walk(step.id, previous, depth + 1, f"{number}.")
        for first, second in zip(taking_part, taking_part[1:], strict=False):
            if (
                (first.id in events and first.flow_role == FlowRole.END.value)
                or (second.id in events and second.flow_role == FlowRole.START.value)
                or first.id in leaves or second.id in entered
            ):
                continue
            same = result.effective[first.id].pool_id == result.effective[second.id].pool_id
            kind = FlowKind.SEQUENCE.value if same else FlowKind.MESSAGE.value
            result.implied.append(Implied(first.id, second.id, kind))
        grouped: dict[str | None, list[str]] = {}
        for step in taking_part:
            grouped.setdefault(result.effective[step.id].pool_id, []).append(step.id)
        for pool, ids in grouped.items():
            result.processes.append(Process(parent, pool, tuple(ids)))

    walk(None, (None, None, None), 0, "")
    result.event_looks = _event_looks(by_id, events, flows, result)
    return result


def _event_looks(
    by_id: Mapping[str, StepIn], events: set[str], flows: list[FlowIn], resolved: Resolved,
) -> dict[str, str]:
    """How each event is drawn: see the design decisions. Message connections take no part."""
    if not events:
        return {}
    following = (FlowKind.SEQUENCE.value, FlowKind.FAILURE.value)
    entered = {f.target_id for f in flows if f.kind in following} | {
        i.target_id for i in resolved.implied if i.kind == FlowKind.SEQUENCE.value
    }
    left = {f.source_id for f in flows if f.kind in following} | {
        i.source_id for i in resolved.implied if i.kind == FlowKind.SEQUENCE.value
    }
    first = {process.step_ids[0] for process in resolved.processes}
    last = {process.step_ids[-1] for process in resolved.processes}
    looks: dict[str, str] = {}
    for step_id in resolved.order:
        if step_id not in events:
            continue
        role = by_id[step_id].flow_role
        automatic = role not in (FlowRole.START.value, FlowRole.END.value)
        if step_id not in entered and (role == FlowRole.START.value or (automatic and step_id in first)):
            looks[step_id] = DrawnEvent.START.value
        elif step_id not in left and (role == FlowRole.END.value or (automatic and step_id in last)):
            looks[step_id] = DrawnEvent.END.value
        else:
            looks[step_id] = DrawnEvent.INTERMEDIATE.value
    return looks


def _parents(by_id: dict[str, StepIn]) -> dict[str, str | None]:
    """Each step's parent with a missing parent, a step's own id and any cycle cut, so every step is reached from the top."""
    parent_of = {
        step.id: step.parent_id if step.parent_id in by_id and step.parent_id != step.id else None
        for step in by_id.values()
    }
    for start in sorted(by_id):
        seen: set[str] = set()
        current: str | None = start
        while current is not None and parent_of[current] is not None:
            if current in seen:
                parent_of[current] = None
                break
            seen.add(current)
            current = parent_of[current]
    return parent_of


def implied_pairs(resolved: Resolved) -> list[tuple[str, str, str]]:
    """The implied connections as `(source, target, kind)` tuples, for cases that compare plain values."""
    return [(i.source_id, i.target_id, i.kind) for i in resolved.implied]


def children_of(steps: Sequence[StepIn]) -> dict[str, list[str]]:
    """`{parent id: child ids}` in sibling order, for the steps that have children."""
    found: dict[str, list[str]] = {}
    for step in sorted(steps, key=lambda s: (s.position, s.id)):
        if step.parent_id is not None:
            found.setdefault(step.parent_id, []).append(step.id)
    return found


def inputs_of_content(content: Mapping[str, Any]) -> tuple[list[StepIn], list[LaneIn], list[FlowIn]]:
    """The inputs of `resolve` for a kept copy (`versions.content_of`): steps, lanes and explicit connections."""
    steps = [
        StepIn(
            id=s["id"], parent_id=s.get("parent_id"), position=s["position"], step_type=s["step_type"],
            place_id=s["lane_id"], stage_id=s["stage_id"], calls=bool(s.get("called_workflow_id")),
            flow_role=s.get("flow_role") or FlowRole.AUTOMATIC.value,
        )
        for s in content["steps"]
    ]
    lanes = [
        LaneIn(id=lane["id"], kind=lane["kind"], pool_id=lane.get("pool_id"), area_id=lane.get("area_id"))
        for lane in content["lanes"]
    ]
    flows = [
        FlowIn(f["source_step_id"], f["target_step_id"], f["flow_kind"])
        for f in content["flows"]
    ]
    return steps, lanes, flows
