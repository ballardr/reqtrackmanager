"""
Module: modules.workflow_capture.bpmn_notation

What BPMN 2.0 notation says that the rest of the module relies on: element names, the kinds of step, the size each is drawn
at, and which connections the notation allows between two kinds of element.

Responsibilities:
- `TAG_BY_TYPE` and `TYPE_BY_TAG`: the element a drawn type is written as and read from.
- `ACTIVITIES`, `EVENTS`, `GATEWAYS`, `SIZES`, `BOUNDARY_SIZE` and its clearances: groups of types and their drawn sizes.
- `ROLE_OF_DRAWN` and `DRAWN_OF_LOOK`: how a drawn event type relates to a stored event's flow role and look.
- `link_problem`: why notation does not allow a connection between two kinds of element.

Design decisions:
- The keys here are drawn types, not stored ones: a stored event is one step type and `start_event`, `intermediate_event`
  and `end_event` are what it is drawn as (`outline.derived_type`), so shapes, sizes and element names are keyed by them.
- A connection's rules never read an event's look: the look follows the connections, so a rule on it would change the
  validity of a stored connection when another one is edited. The export keeps the file valid instead (`bpmn_export`).
- Pure tables and one pure function, shared by the layout, the drawing, the export and the import, so the four agree.
- The same tables exist in the browser (`frontend/src/modules/workflow_capture/bpmnModel.ts`); `bpmnCases.json` holds the
  cases both are tested against.

Dependencies: this module's enums.
"""

from __future__ import annotations

from app.modules.workflow_capture.enums import EVENT_LOOK_LABEL, FLOW_KIND_LABEL, STEP_TYPE_LABEL, FlowKind

BPMN = "http://www.omg.org/spec/BPMN/20100524/MODEL"
BPMNDI = "http://www.omg.org/spec/BPMN/20100524/DI"
DC = "http://www.omg.org/spec/DD/20100524/DC"
DI = "http://www.omg.org/spec/DD/20100524/DI"
TARGET_NAMESPACE = "http://bpmn.io/schema/bpmn"

TAG_BY_TYPE: dict[str, str] = {
    "task": "task", "user_task": "userTask", "service_task": "serviceTask", "manual_task": "manualTask",
    "send_task": "sendTask", "receive_task": "receiveTask", "script_task": "scriptTask",
    "business_rule_task": "businessRuleTask", "start_event": "startEvent",
    "intermediate_event": "intermediateThrowEvent", "end_event": "endEvent",
    "exclusive_gateway": "exclusiveGateway", "parallel_gateway": "parallelGateway",
    "inclusive_gateway": "inclusiveGateway", "event_based_gateway": "eventBasedGateway",
    "complex_gateway": "complexGateway", "call_activity": "callActivity", "sub_process": "subProcess",
    "transaction": "transaction", "adhoc_sub_process": "adHocSubProcess",
    "data_object": "dataObjectReference", "annotation": "textAnnotation",
}
TYPE_BY_TAG: dict[str, str] = {tag: step_type for step_type, tag in TAG_BY_TYPE.items()} | {
    "intermediateCatchEvent": "intermediate_event",
}
#: The flow role a stored event takes from the element it is read from: an entry or exit stays where the file put it.
ROLE_OF_DRAWN: dict[str, str] = {"start_event": "start", "intermediate_event": "automatic", "end_event": "end"}

ACTIVITIES = frozenset({
    "task", "user_task", "service_task", "manual_task", "send_task", "receive_task", "script_task",
    "business_rule_task", "call_activity", "sub_process", "transaction", "adhoc_sub_process",
})
EVENTS = frozenset({"start_event", "intermediate_event", "end_event"})
GATEWAYS = frozenset({
    "exclusive_gateway", "parallel_gateway", "inclusive_gateway", "event_based_gateway", "complex_gateway",
})
#: The size a boundary event is drawn at, as (width, height): small enough to sit on an activity's edge without covering it.
BOUNDARY_SIZE = (24, 24)
#: Space kept between a boundary event and the corner of its edge or the next shape.
BOUNDARY_CLEARANCE = 4
#: How far in from a corner an event on the top edge of an activity stays, so it does not cover the activity's sign.
SIGN_CLEARANCE = 20
#: The activities drawn with a marker (the plus of a sub-process) at the middle of the bottom edge.
BOTTOM_MARKED = frozenset({"sub_process", "call_activity", "transaction", "adhoc_sub_process"})
#: The kinds of end that are not steps: a pool, and an element this module draws as it is without projecting it.
POOL_END = "pool"
OTHER_END = "other"

#: The size a new element of a type is drawn at, as (width, height).
SIZES: dict[str, tuple[int, int]] = {
    **{step_type: (120, 80) for step_type in ACTIVITIES},
    **{step_type: (36, 36) for step_type in EVENTS},
    **{step_type: (50, 50) for step_type in GATEWAYS},
    "data_object": (36, 50), "annotation": (140, 50),
}

def link_problem(kind: str, source_type: str, target_type: str, label: str = "", *, same_pool: bool = True) -> str | None:
    """Why BPMN notation does not allow this connection, or `None` when it does. An end is a step type, `pool`, or `other`."""
    ends = {source_type, target_type}
    if kind == FlowKind.SEQUENCE.value:
        if ends & {"annotation", "data_object"}:
            return "An annotation or data object is joined with an association, not a sequence connection."
        if POOL_END in ends or not same_pool:
            return "A sequence connection cannot leave its pool."
        return None
    if kind == FlowKind.MESSAGE.value:
        if same_pool:
            return "A message connection joins two different pools."
        if ends & {"annotation", "data_object"} or ends & GATEWAYS:
            return "A message connection joins activities, events and pools."
        return None
    if kind == FlowKind.FAILURE.value:
        if source_type not in ACTIVITIES:
            return "A failure path starts at a task or sub-process."
        if target_type in ("annotation", "data_object"):
            return "A failure path cannot lead to an annotation or a data object."
        if POOL_END in ends or not same_pool:
            return "A failure path cannot leave its pool."
        return None
    if kind == FlowKind.ASSOCIATION.value:
        if label:
            return "BPMN gives an association no label."
        if "annotation" in ends:
            return None
        if "data_object" in ends and ends & ACTIVITIES:
            return None
        return "An association joins an annotation to a step, or a data object to a task or sub-process."
    return f"A BPMN diagram has no {FLOW_KIND_LABEL.get(kind, kind).lower()} connections."


def default_name(step_type: str) -> str:
    """The name a step takes when its element has none: the label of its type, or of the drawn event it is."""
    return STEP_TYPE_LABEL.get(step_type) or EVENT_LOOK_LABEL[step_type.removesuffix("_event")]
