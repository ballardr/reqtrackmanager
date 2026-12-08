"""
Module: modules.workflow_capture.enums

The module's closed vocabularies and the labels a person sees for them: a workflow's status and perspective, a
diagram's kind, a step's type, a lane's kind, a flow's kind, what caused a version and what diagrams a workflow needs.

Design decisions:
- Stored as plain strings, so adding a value needs no database type change; the API validates against these enums.
- The step types are the BPMN 2.0 elements used to document a workflow, plus `blueprint_step` for a cell of a service
  blueprint, whose meaning comes from the lane it sits in.
"""

from __future__ import annotations

import enum


class WorkflowStatus(str, enum.Enum):
    """Where a workflow is in its life."""

    DRAFT = "draft"
    IN_REVIEW = "in_review"
    ACTIVE = "active"
    ARCHIVED = "archived"


class Perspective(str, enum.Enum):
    """Whether a workflow describes how work is done or how it is proposed to be done."""

    CURRENT = "current"
    PROPOSED = "proposed"


class DiagramKind(str, enum.Enum):
    """How a diagram of a workflow is authored."""

    WRITTEN = "written"
    BPMN = "bpmn"
    SERVICE_BLUEPRINT = "service_blueprint"


class StepType(str, enum.Enum):
    """What a step of a diagram is."""

    TASK = "task"
    USER_TASK = "user_task"
    SERVICE_TASK = "service_task"
    MANUAL_TASK = "manual_task"
    SEND_TASK = "send_task"
    RECEIVE_TASK = "receive_task"
    SCRIPT_TASK = "script_task"
    BUSINESS_RULE_TASK = "business_rule_task"
    START_EVENT = "start_event"
    INTERMEDIATE_EVENT = "intermediate_event"
    END_EVENT = "end_event"
    EXCLUSIVE_GATEWAY = "exclusive_gateway"
    PARALLEL_GATEWAY = "parallel_gateway"
    INCLUSIVE_GATEWAY = "inclusive_gateway"
    EVENT_BASED_GATEWAY = "event_based_gateway"
    COMPLEX_GATEWAY = "complex_gateway"
    CALL_ACTIVITY = "call_activity"
    SUB_PROCESS = "sub_process"
    TRANSACTION = "transaction"
    ADHOC_SUB_PROCESS = "adhoc_sub_process"
    DATA_OBJECT = "data_object"
    ANNOTATION = "annotation"
    BLUEPRINT_STEP = "blueprint_step"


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


class ContentRule(str, enum.Enum):
    """What diagrams a workflow needs before it may be submitted or activated."""

    OPTIONAL = "optional"
    NO_EMPTY_DIAGRAMS = "no_empty_diagrams"
    DIAGRAM_REQUIRED = "diagram_required"


class VersionEvent(str, enum.Enum):
    """What caused a version of a workflow to be kept."""

    SAVED = "saved"
    SUBMITTED = "submitted"
    WITHDRAWN = "withdrawn"
    RETURNED = "returned"
    ACTIVATED = "activated"
    ARCHIVED = "archived"
    REINSTATED = "reinstated"
    BEFORE_RESTORE = "before_restore"
    BEFORE_CONVERSION = "before_conversion"
    DISCARDED = "discarded"


CONTENT_RULE_LABEL: dict[str, str] = {
    "optional": "Not required", "no_empty_diagrams": "No empty diagrams",
    "diagram_required": "A diagram with steps required",
}
VERSION_EVENT_LABEL: dict[str, str] = {
    "saved": "Saved", "submitted": "Submitted for review", "withdrawn": "Withdrawn", "returned": "Returned to draft",
    "activated": "Activated", "archived": "Archived", "reinstated": "Reinstated", "before_restore": "Before a restore",
    "before_conversion": "Before conversion to BPMN", "discarded": "Discarded revision",
}
WORKFLOW_STATUS_LABEL: dict[str, str] = {
    "draft": "Draft", "in_review": "In review", "active": "Active", "archived": "Archived",
}
PERSPECTIVE_LABEL: dict[str, str] = {"current": "Current", "proposed": "Proposed"}
DIAGRAM_KIND_LABEL: dict[str, str] = {"written": "Written", "bpmn": "BPMN", "service_blueprint": "Service blueprint"}
STEP_TYPE_LABEL: dict[str, str] = {
    "task": "Task", "user_task": "User task", "service_task": "Service task", "manual_task": "Manual task",
    "send_task": "Send task", "receive_task": "Receive task", "script_task": "Script task",
    "business_rule_task": "Business rule task", "start_event": "Start event",
    "intermediate_event": "Intermediate event", "end_event": "End event", "exclusive_gateway": "Exclusive gateway",
    "parallel_gateway": "Parallel gateway", "inclusive_gateway": "Inclusive gateway",
    "event_based_gateway": "Event-based gateway", "complex_gateway": "Complex gateway", "call_activity": "Call activity",
    "sub_process": "Sub-process", "transaction": "Transaction", "adhoc_sub_process": "Ad-hoc sub-process",
    "data_object": "Data object", "annotation": "Annotation",
    "blueprint_step": "Blueprint step",
}
LANE_KIND_LABEL: dict[str, str] = {"pool": "Pool", "lane": "Lane"}
FLOW_KIND_LABEL: dict[str, str] = {
    "sequence": "Sequence", "message": "Message", "association": "Association", "failure": "Failure",
}
