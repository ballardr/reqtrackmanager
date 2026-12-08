"""
Module: modules.workflow_capture.schemas

The request and response shapes of the module's API.

Design decisions:
- An update names only the fields it changes (`model_fields_set`), and quotes the `row_version` it was based on.
- A list row (`WorkflowOut`, `StepOut`) derives from `ProjectScopedRow`, so a list widened to related projects can
  say where each row came from.
- `derived_from` is a reference that is `locked` when the caller cannot open its owner: it then carries no title.
- While an active workflow is being revised, the detail holds either the draft or the version still served
  (`revision.showing`).

Dependencies: `schemas.principal`, `schemas.project_scope`, this module's enums.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.modules.workflow_capture.bpmn_xml import MAX_CONTAINERS, MAX_ID, MAX_NODES, MAX_XML_BYTES
from app.modules.workflow_capture.constants import COMMENT_MAX, NAME_MAX, TEXT_MAX
from app.modules.workflow_capture.enums import (
    ContentRule,
    DiagramKind,
    FlowKind,
    LaneKind,
    Perspective,
    StepType,
    WorkflowStatus,
)
from app.schemas.principal import PrincipalOut, PrincipalRef
from app.schemas.project_scope import ProjectScopedRow

_NAME = Field(min_length=1, max_length=NAME_MAX)
_OPTIONAL_NAME = Field(default=None, min_length=1, max_length=NAME_MAX)


class WorkflowCreate(BaseModel):
    """A new workflow. It starts as a draft; `activate` also activates it, where no approval is required."""

    title: str = _NAME
    purpose: str = Field(default="", max_length=TEXT_MAX)
    description: str = Field(default="", max_length=TEXT_MAX)
    perspective: Perspective = Perspective.CURRENT
    default_failure_description: str = Field(default="", max_length=TEXT_MAX)
    derived_from_workflow_id: uuid.UUID | None = None
    owner: PrincipalRef | None = None
    activate: bool = False


class WorkflowUpdate(BaseModel):
    """Changes to a workflow; an omitted field is unchanged."""

    row_version: int
    title: str | None = _OPTIONAL_NAME
    purpose: str | None = Field(default=None, max_length=TEXT_MAX)
    description: str | None = Field(default=None, max_length=TEXT_MAX)
    perspective: Perspective | None = None
    default_failure_description: str | None = Field(default=None, max_length=TEXT_MAX)
    default_failure_step_id: uuid.UUID | None = None
    derived_from_workflow_id: uuid.UUID | None = None
    owner: PrincipalRef | None = None


class DiagramCreate(BaseModel):
    """A new diagram of a workflow."""

    name: str = _NAME
    kind: DiagramKind = DiagramKind.WRITTEN
    is_primary: bool = False


class DiagramUpdate(BaseModel):
    """Changes to a diagram; an omitted field is unchanged."""

    row_version: int
    name: str | None = _OPTIONAL_NAME
    position: int | None = Field(default=None, ge=0)
    is_primary: bool | None = None


class LaneCreate(BaseModel):
    """A new pool or lane, added after the diagram's existing ones."""

    name: str = _NAME
    kind: LaneKind = LaneKind.LANE


class LaneUpdate(BaseModel):
    """Changes to a lane; an omitted field is unchanged."""

    name: str | None = _OPTIONAL_NAME
    kind: LaneKind | None = None
    position: int | None = Field(default=None, ge=0)


class StepCreate(BaseModel):
    """A new step, added after the diagram's existing ones unless `position` is given."""

    name: str = _NAME
    description: str = Field(default="", max_length=TEXT_MAX)
    step_type: StepType = StepType.TASK
    lane_id: uuid.UUID | None = None
    position: int | None = Field(default=None, ge=0)


class StepUpdate(BaseModel):
    """Changes to a step; an omitted field is unchanged."""

    row_version: int
    name: str | None = _OPTIONAL_NAME
    description: str | None = Field(default=None, max_length=TEXT_MAX)
    step_type: StepType | None = None
    lane_id: uuid.UUID | None = None
    position: int | None = Field(default=None, ge=0)


class FlowCreate(BaseModel):
    """A new connection between two steps of one diagram."""

    source_step_id: uuid.UUID
    target_step_id: uuid.UUID
    flow_kind: FlowKind = FlowKind.SEQUENCE
    label: str = Field(default="", max_length=NAME_MAX)


class FlowUpdate(BaseModel):
    """Changes to a flow; an omitted field is unchanged."""

    source_step_id: uuid.UUID | None = None
    target_step_id: uuid.UUID | None = None
    flow_kind: FlowKind | None = None
    label: str | None = Field(default=None, max_length=NAME_MAX)


class DrawingSave(BaseModel):
    """The whole drawing of a BPMN diagram, quoting the diagram's `row_version`.

    `linked_steps` says what happens to steps with links or comments whose element the drawing does not hold. `placed`
    names the elements that stand for steps which were not on the drawing, as `{element id: step id}`.
    """

    row_version: int
    xml: str = Field(min_length=1, max_length=MAX_XML_BYTES)
    linked_steps: Literal["delete", "keep"] | None = None
    placed: dict[Annotated[str, Field(max_length=MAX_ID)], uuid.UUID] = Field(default_factory=dict, max_length=MAX_NODES)


class DrawingConvert(BaseModel):
    """The drawing made of a written diagram, quoting the diagram's `row_version`. `placed` and `placed_lanes` name the
    elements that stand for its steps and lanes, as `{element id: row id}`."""

    row_version: int
    xml: str = Field(min_length=1, max_length=MAX_XML_BYTES)
    placed: dict[Annotated[str, Field(max_length=MAX_ID)], uuid.UUID] = Field(default_factory=dict, max_length=MAX_NODES)
    placed_lanes: dict[Annotated[str, Field(max_length=MAX_ID)], uuid.UUID] = Field(
        default_factory=dict, max_length=MAX_CONTAINERS,
    )


class DrawingImport(BaseModel):
    """A BPMN 2.0 document to add as a new diagram."""

    name: str = _NAME
    xml: str = Field(min_length=1, max_length=MAX_XML_BYTES)


class WorkflowRef(BaseModel):
    """Another workflow named by a record. `locked` means the caller cannot open it, so only its id is given."""

    id: uuid.UUID
    locked: bool = False
    unique_code: str | None = None
    title: str | None = None
    project_id: uuid.UUID | None = None
    organization_id: uuid.UUID | None = None


class WorkflowOut(ProjectScopedRow):
    """A workflow as a list row."""

    id: uuid.UUID
    project_id: uuid.UUID | None
    organization_id: uuid.UUID | None
    unique_code: str
    title: str
    purpose: str
    description: str
    perspective: str
    default_failure_description: str = ""
    default_failure_step_id: uuid.UUID | None = None
    derived_from: WorkflowRef | None = None
    status: str
    has_pending_revision: bool = False
    owner: PrincipalOut | None = None
    diagram_count: int = 0
    step_count: int = 0
    row_version: int
    created_at: datetime
    updated_at: datetime


class LaneOut(BaseModel):
    """A pool or lane."""

    id: uuid.UUID
    name: str
    kind: str
    position: int
    diagram_element_id: str | None = None


class FlowOut(BaseModel):
    """A connection between two steps."""

    id: uuid.UUID
    source_step_id: uuid.UUID
    target_step_id: uuid.UUID
    flow_kind: str
    label: str
    diagram_element_id: str | None = None


class StepOut(ProjectScopedRow):
    """A step, with where it sits."""

    id: uuid.UUID
    project_id: uuid.UUID | None
    organization_id: uuid.UUID | None
    unique_code: str
    name: str
    description: str
    step_type: str
    position: int
    lane_id: uuid.UUID | None
    lane_name: str | None = None
    diagram_element_id: str | None = None
    diagram_id: uuid.UUID
    diagram_name: str
    workflow_id: uuid.UUID
    workflow_code: str
    workflow_title: str
    row_version: int
    created_at: datetime
    updated_at: datetime


class DiagramOut(BaseModel):
    """A diagram with what it holds."""

    id: uuid.UUID
    workflow_id: uuid.UUID
    name: str
    kind: str
    position: int
    is_primary: bool
    row_version: int
    lanes: list[LaneOut] = Field(default_factory=list)
    steps: list[StepOut] = Field(default_factory=list)
    flows: list[FlowOut] = Field(default_factory=list)


class DrawingOut(BaseModel):
    """A BPMN diagram with its document. `row_version` of the diagram is 0 for the version still served. `warnings` says
    what an import could not carry over."""

    diagram: DiagramOut
    xml: str
    warnings: list[str] = Field(default_factory=list)


class RevisionOut(BaseModel):
    """A revision of an active workflow that is pending: the version still served and which content is shown."""

    active_version_no: int
    showing: Literal["draft", "active"]


class WorkflowDetailOut(WorkflowOut):
    """A workflow with its diagrams and what the caller may do with its state."""

    diagrams: list[DiagramOut] = Field(default_factory=list)
    approval_required: bool = False
    allowed_next_statuses: list[str] = Field(default_factory=list)
    return_needs_comment: bool = False
    revision: RevisionOut | None = None


class TransitionRequest(BaseModel):
    """A move to another state, quoting the `row_version` it was decided on."""

    to: WorkflowStatus
    row_version: int
    comment: str = Field(default="", max_length=COMMENT_MAX)


class VersionSave(BaseModel):
    """A copy kept on request."""

    comment: str = Field(default="", max_length=COMMENT_MAX)


class VersionOut(BaseModel):
    """A kept copy as a list row. `is_active` marks the one still served while a revision is pending."""

    id: uuid.UUID
    version_no: int
    event: str
    comment: str
    created_by: PrincipalOut
    created_at: datetime
    is_active: bool = False


class VersionDetailOut(VersionOut):
    """A kept copy with its content."""

    title: str
    purpose: str
    description: str
    perspective: str
    default_failure_description: str = ""
    default_failure_step_id: uuid.UUID | None = None
    diagrams: list[DiagramOut] = Field(default_factory=list)


class FlowProblemOut(BaseModel):
    """One thing the flow check found. An `error` blocks submitting and activating; a `warning` does not."""

    severity: Literal["error", "warning"]
    code: str
    message: str
    diagram_id: uuid.UUID | None = None
    step_id: uuid.UUID | None = None
    step_code: str | None = None


class FlowCheckOut(BaseModel):
    """The result of the flow check."""

    error_count: int
    warning_count: int
    problems: list[FlowProblemOut] = Field(default_factory=list)


class ProjectContentSettingsOut(BaseModel):
    """What diagrams a project's workflows need, and where that comes from."""

    content_rule: ContentRule
    source: Literal["project", "parent_project", "organization", "default"]
    own_content_rule: ContentRule | None
    organization_default: ContentRule
    locked: bool


class ProjectContentSettingsUpdate(BaseModel):
    """A project's own choice; null inherits."""

    content_rule: ContentRule | None


class OrgContentSettingsOut(BaseModel):
    """The organisation's default and whether projects are bound by it."""

    content_rule: ContentRule
    locked: bool


class OrgContentSettingsUpdate(BaseModel):
    """The organisation's default and whether projects are bound by it."""

    content_rule: ContentRule
    locked: bool = False


class RestoreRequest(BaseModel):
    """Restores a version. `linked_steps` says what happens to steps with links or comments that the version lacks."""

    row_version: int
    linked_steps: Literal["delete", "keep"] | None = None


class DiscardRevisionRequest(BaseModel):
    """Discards a pending revision. `delete_links` confirms the loss of the links of steps only the revision has."""

    row_version: int
    delete_links: bool = False


class ProjectApprovalSettingsOut(BaseModel):
    """The approval setting as it applies to a project.

    `source` is where `approval_required` comes from: the project's own choice, a parent project's, the organisation's
    default, the built-in value, or the project's approval policy.
    """

    approval_required: bool
    source: Literal["project", "parent_project", "organization", "default", "policy"]
    own_approval_required: bool | None
    organization_default: bool
    locked: bool


class ProjectApprovalSettingsUpdate(BaseModel):
    """A project's own choice; null inherits."""

    approval_required: bool | None


class OrgApprovalSettingsOut(BaseModel):
    """The organisation's default and whether projects are bound by it."""

    approval_required: bool
    locked: bool


class OrgApprovalSettingsUpdate(BaseModel):
    """The organisation's default and whether projects are bound by it."""

    approval_required: bool
    locked: bool = False


class CapabilitiesOut(BaseModel):
    """What the caller may change here."""

    manage_workflows: bool
    manage_steps: bool
    approve_workflows: bool
    approval_required: bool
