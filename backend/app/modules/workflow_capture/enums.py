"""
Module: modules.workflow_capture.enums

The module's closed vocabularies and the labels a person sees for them: a workflow's status, the views
of its one set of steps, a step's type, a lane's kind, the standard areas of a service blueprint, a flow's kind, what
caused a version and what content a workflow needs.

Design decisions:
- Stored as plain strings, so adding a value needs no database type change; the API validates against these enums.
- The step types are the BPMN 2.0 elements used to document a workflow. An event is one stored type; whether it is drawn
  as a start, intermediate or end event is derived from its connections (`DrawnEvent`, never stored) and its `FlowRole`
  covers what the order cannot say. A step that calls a workflow is drawn as a call
  activity and a step with children as a sub-process, so neither is a type of its own; a transaction and an ad-hoc
  sub-process are container variants.
- A service blueprint's areas belong to the workflow (`workflow_areas`); `STANDARD_AREAS` is only what *Use the standard
  areas* creates.
"""

from __future__ import annotations

import enum


class WorkflowStatus(str, enum.Enum):
    """Where a workflow is in its life. `WITHDRAWN` is an approved workflow that left use and `ABANDONED` one dropped before it was
    approved, each with a reason (`services.withdrawal`). The values `in_review` and `archived` are accepted on input as
    `UNDER_REVIEW` and `WITHDRAWN`."""

    DRAFT = "draft"
    UNDER_REVIEW = "under_review"
    APPROVED = "approved"
    WITHDRAWN = "withdrawn"
    ABANDONED = "abandoned"

    @classmethod
    def _missing_(cls, value: object) -> WorkflowStatus | None:
        """Accepts the values an earlier release stored or exported."""
        return {"in_review": cls.UNDER_REVIEW, "archived": cls.WITHDRAWN}.get(str(value))


class ViewKind(str, enum.Enum):
    """One way of showing a workflow's steps."""

    OUTLINE = "outline"
    BPMN = "bpmn"
    BLUEPRINT = "blueprint"


class StepType(str, enum.Enum):
    """What a step is."""

    TASK = "task"
    USER_TASK = "user_task"
    SERVICE_TASK = "service_task"
    MANUAL_TASK = "manual_task"
    SEND_TASK = "send_task"
    RECEIVE_TASK = "receive_task"
    SCRIPT_TASK = "script_task"
    BUSINESS_RULE_TASK = "business_rule_task"
    EVENT = "event"
    EXCLUSIVE_GATEWAY = "exclusive_gateway"
    PARALLEL_GATEWAY = "parallel_gateway"
    INCLUSIVE_GATEWAY = "inclusive_gateway"
    EVENT_BASED_GATEWAY = "event_based_gateway"
    COMPLEX_GATEWAY = "complex_gateway"
    TRANSACTION = "transaction"
    ADHOC_SUB_PROCESS = "adhoc_sub_process"
    DATA_OBJECT = "data_object"
    ANNOTATION = "annotation"


class FlowRole(str, enum.Enum):
    """What an event does to the flow where the outline cannot say: it begins a process, ends one, or follows the order."""

    AUTOMATIC = "automatic"
    START = "start"
    END = "end"


class EventTrigger(str, enum.Enum):
    """What an event waits for, or what causes it: nothing in particular, a message or input, a point in time or a condition.

    It is a marker inside the event's symbol and never changes how the event is drawn (`DrawnEvent`).
    """

    NONE = "none"
    MESSAGE = "message"
    TIMER = "timer"
    CONDITION = "condition"


class DrawnEvent(str, enum.Enum):
    """How an event is drawn, derived from its connections and never stored (`outline.Resolved.event_looks`)."""

    START = "start"
    INTERMEDIATE = "intermediate"
    END = "end"


class LaneKind(str, enum.Enum):
    """A pool (a participant) or a lane (a role within one, or a row of a service blueprint)."""

    POOL = "pool"
    LANE = "lane"


class FlowKind(str, enum.Enum):
    """What a directed connection between two steps means."""

    SEQUENCE = "sequence"
    MESSAGE = "message"
    ASSOCIATION = "association"
    FAILURE = "failure"


class LaneLabel(str, enum.Enum):
    """What a drawing writes on a lane that has an actor."""

    NAME = "name"
    NAME_AND_ACTOR = "name_and_actor"
    ACTOR = "actor"


class LineNames(str, enum.Enum):
    """Where a service blueprint writes the names of its three lines."""

    HEADER = "header"
    RIGHT = "right"
    HIDDEN = "hidden"


class ContentRule(str, enum.Enum):
    """What steps a workflow needs before it may be submitted or approved."""

    OPTIONAL = "optional"
    STEPS_REQUIRED = "steps_required"


class TypeRule(str, enum.Enum):
    """Whether a workflow needs a type: not at all, before it is submitted or approved, or from the moment it is created."""

    OPTIONAL = "optional"
    REQUIRED_TO_APPROVE = "required_to_approve"
    REQUIRED_ON_CREATE = "required_on_create"


class VersionEvent(str, enum.Enum):
    """What caused a version of a workflow to be kept."""

    SAVED = "saved"
    SUBMITTED = "submitted"
    WITHDRAWN = "withdrawn"
    RETURNED = "returned"
    APPROVED = "approved"
    ABANDONED = "abandoned"
    LEFT_USE = "left_use"
    REINSTATED = "reinstated"
    BEFORE_RESTORE = "before_restore"
    IMPORTED = "imported"
    DISCARDED = "discarded"
    PUBLISHED = "published"
    COPIED = "copied"
    PUBLISHED_FROM_PROJECT = "published_from_project"
    BEFORE_REPUBLISH = "before_republish"


class PublishSource(str, enum.Enum):
    """Which content of a project workflow is published to the organisation."""

    APPROVED = "approved"
    DRAFT = "draft"


CONTENT_RULE_LABEL: dict[str, str] = {"optional": "Not required", "steps_required": "Steps required"}
TYPE_RULE_LABEL: dict[str, str] = {
    "optional": "Optional", "required_to_approve": "Required to submit or approve", "required_on_create": "Required when created",
}
#: The events that make a workflow's content the one an approver approved.
APPROVAL_EVENTS: tuple[VersionEvent, ...] = (VersionEvent.APPROVED,)
VERSION_EVENT_LABEL: dict[str, str] = {
    "saved": "Saved", "submitted": "Submitted for review", "withdrawn": "Withdrawn", "returned": "Returned to draft",
    "approved": "Approved", "abandoned": "Abandoned", "left_use": "Withdrawn from use", "reinstated": "Reinstated",
    "before_restore": "Before a restore",
    "imported": "Imported from a BPMN file", "discarded": "Discarded revision",
    "published": "Published to organisation", "published_from_project": "Published from a project",
    "before_republish": "Before publishing again", "copied": "Copied from a workflow",
}


class ConnectionRouting(str, enum.Enum):
    """How connections that arrive at or leave from one side of a shape are drawn."""

    MERGE = "merge"
    SEPARATE = "separate"


class BoundarySymbol(str, enum.Enum):
    """The mark an error boundary event is drawn with in the BPMN view and its downloads."""

    CROSS = "cross"
    BOLT = "bolt"
    EXCLAMATION = "exclamation"


class BoundaryPosition(str, enum.Enum):
    """Where an error boundary event is drawn relative to the edge of its activity."""

    ON_EDGE = "on_edge"
    OUTSIDE = "outside"


#: The statuses of a workflow that left use or was dropped.
ENDED_STATUSES: frozenset[str] = frozenset({"withdrawn", "abandoned"})
WORKFLOW_STATUS_LABEL: dict[str, str] = {
    "draft": "Draft", "under_review": "Under review", "approved": "Approved", "withdrawn": "Withdrawn", "abandoned": "Abandoned",
}
LANE_LABEL_LABEL: dict[str, str] = {"name": "Lane name", "name_and_actor": "Lane name and actor", "actor": "Actor"}
LINE_NAMES_LABEL: dict[str, str] = {"header": "Header column", "right": "Right edge", "hidden": "Hidden"}
CONNECTION_ROUTING_LABEL: dict[str, str] = {"merge": "Merge", "separate": "Separate"}
BOUNDARY_SYMBOL_LABEL: dict[str, str] = {"cross": "Cross", "bolt": "Lightning bolt", "exclamation": "Exclamation mark"}
BOUNDARY_POSITION_LABEL: dict[str, str] = {"on_edge": "On the edge", "outside": "Outside the edge"}
VIEW_KIND_LABEL: dict[str, str] = {"outline": "Outline", "bpmn": "BPMN", "blueprint": "Service blueprint"}
STEP_TYPE_LABEL: dict[str, str] = {
    "task": "Task", "user_task": "User task", "service_task": "Service task", "manual_task": "Manual task",
    "send_task": "Send task", "receive_task": "Receive task", "script_task": "Script task",
    "business_rule_task": "Business rule task", "event": "Event", "exclusive_gateway": "Exclusive gateway",
    "parallel_gateway": "Parallel gateway", "inclusive_gateway": "Inclusive gateway",
    "event_based_gateway": "Event-based gateway", "complex_gateway": "Complex gateway", "transaction": "Transaction",
    "adhoc_sub_process": "Ad-hoc sub-process", "data_object": "Data object", "annotation": "Annotation",
}
#: The step types the type chooser lists first when nobody has chosen another list (`settings.COMMON_STEP_TYPES`), in the
#: order of `StepType`.
DEFAULT_COMMON_STEP_TYPES: tuple[str, ...] = (
    "task", "user_task", "service_task", "event", "exclusive_gateway", "parallel_gateway",
)
FLOW_ROLE_LABEL: dict[str, str] = {
    "automatic": "Automatic", "start": "Starts the flow here", "end": "Ends the flow here",
}
EVENT_TRIGGER_LABEL: dict[str, str] = {
    "none": "None", "message": "Message or input", "timer": "Timer", "condition": "Condition",
}
#: What an event is called once its look is known, the label shown beside it.
EVENT_LOOK_LABEL: dict[str, str] = {"start": "Start event", "intermediate": "Intermediate event", "end": "End event"}
LANE_KIND_LABEL: dict[str, str] = {"pool": "Pool", "lane": "Lane"}
#: What *Use the standard areas* creates, top to bottom: the name and the line drawn above the area (empty for none).
STANDARD_AREAS: tuple[tuple[str, str], ...] = (
    ("Physical evidence", ""),
    ("Customer actions", ""),
    ("Frontstage actions", "Line of interaction"),
    ("Backstage actions", "Line of visibility"),
    ("Support processes", "Line of internal interaction"),
)
FLOW_KIND_LABEL: dict[str, str] = {
    "sequence": "Sequence", "message": "Message", "association": "Association", "failure": "Failure",
}
