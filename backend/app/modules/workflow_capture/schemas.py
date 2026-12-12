"""
Module: modules.workflow_capture.schemas

The request and response shapes of the module's API.

Design decisions:
- An update names only the fields it changes (`model_fields_set`), and quotes the `row_version` it was based on.
- A list row (`WorkflowOut`, `StepOut`) derives from `ProjectScopedRow`, so a list widened to related projects can
  say where each row came from.
- A step is shown with its own place (`lane_id`, `stage_id`) and its effective one (`outline`), so a screen never
  re-derives the inheritance from stored rows alone.
- `derived_from` is a reference that is `locked` when the caller cannot open its owner: it then carries no title.
- While an active workflow is being revised, the detail holds either the draft or the version still served
  (`revision.showing`).

Dependencies: `schemas.principal`, `schemas.project_scope`, this module's enums.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.modules.workflow_capture.constants import (
    COMMENT_MAX,
    MAX_BPMN_BYTES,
    MAX_STEP_CONNECTIONS,
    MAX_STEPS,
    NAME_MAX,
    TEXT_MAX,
)
from app.modules.workflow_capture.enums import (
    BoundaryPosition,
    BoundarySymbol,
    ConnectionRouting,
    ContentRule,
    FlowKind,
    FlowRole,
    LaneKind,
    LaneLabel,
    LineNames,
    Perspective,
    PublishSource,
    StepType,
    ViewKind,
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
    lane_label: LaneLabel = LaneLabel.NAME
    line_names: LineNames = LineNames.HEADER
    connection_routing: ConnectionRouting = ConnectionRouting.MERGE
    boundary_symbol: BoundarySymbol = BoundarySymbol.CROSS
    boundary_position: BoundaryPosition = BoundaryPosition.ON_EDGE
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
    lane_label: LaneLabel | None = None
    line_names: LineNames | None = None
    connection_routing: ConnectionRouting | None = None
    boundary_symbol: BoundarySymbol | None = None
    boundary_position: BoundaryPosition | None = None
    default_failure_description: str | None = Field(default=None, max_length=TEXT_MAX)
    default_failure_step_id: uuid.UUID | None = None
    derived_from_workflow_id: uuid.UUID | None = None
    owner: PrincipalRef | None = None


class LaneCreate(BaseModel):
    """A new pool or lane, added after the existing pools, or after the lanes of its pool."""

    name: str = _NAME
    kind: LaneKind = LaneKind.LANE
    pool_id: uuid.UUID | None = None
    area_id: uuid.UUID | None = None


class LaneUpdate(BaseModel):
    """Changes to a lane; an omitted field is unchanged, and a null `pool_id` or `area_id` clears it."""

    name: str | None = _OPTIONAL_NAME
    pool_id: uuid.UUID | None = None
    area_id: uuid.UUID | None = None
    position: int | None = Field(default=None, ge=0)


class AreaCreate(BaseModel):
    """A new area of a service blueprint, added after the existing ones."""

    name: str = _NAME
    line_above: bool = False
    line_label: str = Field(default="", max_length=NAME_MAX)


class AreaUpdate(BaseModel):
    """Changes to an area; an omitted field is unchanged."""

    name: str | None = _OPTIONAL_NAME
    line_above: bool | None = None
    line_label: str | None = Field(default=None, max_length=NAME_MAX)
    position: int | None = Field(default=None, ge=0)


class StageCreate(BaseModel):
    """A new stage of a service blueprint, added after the existing ones."""

    name: str = _NAME


class StageUpdate(BaseModel):
    """Changes to a stage; an omitted field is unchanged."""

    name: str | None = _OPTIONAL_NAME
    position: int | None = Field(default=None, ge=0)


class StepConnectionCreate(BaseModel):
    """One explicit connection made together with a new step: from `step_id` to the new step (`from`), or from the new
    step to `step_id` (`to`)."""

    step_id: uuid.UUID
    direction: Literal["from", "to"]
    flow_kind: FlowKind = FlowKind.SEQUENCE
    label: str = Field(default="", max_length=NAME_MAX)


class StepCreate(BaseModel):
    """A new step: the last child of `parent_step_id` (the top level when omitted), or at `position` among its siblings,
    or right after `after_step_id`. A step that sets no `lane_id` or `stage_id` continues the previous step's.
    `connections` are made in the same request, so a refused connection stores neither the step nor the others. A step
    placed after an event whose role ends the flow is not entered from the order, so that placement needs a connection into
    the step. `flow_role` is for an event only."""

    name: str = _NAME
    description: str = Field(default="", max_length=TEXT_MAX)
    step_type: StepType = StepType.TASK
    flow_role: FlowRole = FlowRole.AUTOMATIC
    lane_id: uuid.UUID | None = None
    stage_id: uuid.UUID | None = None
    parent_step_id: uuid.UUID | None = None
    position: int | None = Field(default=None, ge=0)
    after_step_id: uuid.UUID | None = None
    called_workflow_id: uuid.UUID | None = None
    connections: list[StepConnectionCreate] = Field(default_factory=list, max_length=MAX_STEP_CONNECTIONS)


class StepUpdate(BaseModel):
    """Changes to a step; an omitted field is unchanged, and a null `lane_id`, `stage_id` or `called_workflow_id` clears it.
    `bpmn_x` and `bpmn_y` are given together, or both null to leave the position to the layout."""

    row_version: int
    name: str | None = _OPTIONAL_NAME
    description: str | None = Field(default=None, max_length=TEXT_MAX)
    step_type: StepType | None = None
    flow_role: FlowRole | None = None
    lane_id: uuid.UUID | None = None
    stage_id: uuid.UUID | None = None
    called_workflow_id: uuid.UUID | None = None
    bpmn_x: int | None = None
    bpmn_y: int | None = None


class StepMove(BaseModel):
    """Where a step goes in the outline: under `parent_step_id` (the top level when null), at `position` among its new
    siblings or right after `after_step_id`, else last."""

    parent_step_id: uuid.UUID | None = None
    position: int | None = Field(default=None, ge=0)
    after_step_id: uuid.UUID | None = None


class ViewsUpdate(BaseModel):
    """Which views of the workflow are hidden. At least one stays visible; the data of a hidden view is kept."""

    hidden_views: list[ViewKind] = Field(default_factory=list, max_length=3)


class PlacesUpdate(BaseModel):
    """The places of the shapes of the BPMN view that no record holds, replacing the stored ones (`drawing_places`). A key
    whose records are gone, or an invalid place, is left out."""

    places: dict[str, dict[str, Any]] = Field(default_factory=dict, max_length=2000)


class FlowCreate(BaseModel):
    """A new connection between two steps of one workflow."""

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


class WorkflowRef(BaseModel):
    """Another workflow named by a record. `locked` means the caller cannot open it, so only its id is given.
    `from_project_code` is the code of the project that owns it, absent for the organisation's."""

    id: uuid.UUID
    locked: bool = False
    unique_code: str | None = None
    title: str | None = None
    project_id: uuid.UUID | None = None
    organization_id: uuid.UUID | None = None
    from_project_code: str | None = None


class ProposalOut(WorkflowRef):
    """A workflow drawn up from another one, with where it stands."""

    status: str | None = None
    perspective: str | None = None
    adopted_at: datetime | None = None


class CallRef(BaseModel):
    """The workflow a step calls. `locked` means the caller cannot open it, so nothing about it is given."""

    locked: bool = False
    workflow_id: uuid.UUID | None = None
    unique_code: str | None = None
    title: str | None = None
    project_id: uuid.UUID | None = None
    organization_id: uuid.UUID | None = None
    status: str | None = None
    from_project_code: str | None = None


class CallTarget(BaseModel):
    """A workflow a step may call."""

    workflow_id: uuid.UUID
    unique_code: str
    title: str
    project_id: uuid.UUID | None
    organization_id: uuid.UUID | None
    status: str
    from_project_code: str | None = None


class CallerOut(BaseModel):
    """A step that calls a workflow."""

    workflow_id: uuid.UUID
    unique_code: str
    title: str
    project_id: uuid.UUID | None
    organization_id: uuid.UUID | None
    step_id: uuid.UUID
    step_code: str
    step_name: str
    target_workflow_id: uuid.UUID
    from_project_code: str | None = None


class UsedByOut(BaseModel):
    """What calls one or more workflows: the callers the reader may be told about, and how many more there are."""

    callers: list[CallerOut] = Field(default_factory=list)
    hidden: int = 0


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
    lane_label: str = "name"
    line_names: str = "header"
    connection_routing: str = "merge"
    boundary_symbol: str = "cross"
    boundary_position: str = "on_edge"
    hidden_views: list[str] = Field(default_factory=list)
    default_failure_description: str = ""
    default_failure_step_id: uuid.UUID | None = None
    derived_from: WorkflowRef | None = None
    adopted_at: datetime | None = None
    status: str
    has_pending_revision: bool = False
    owner: PrincipalOut | None = None
    step_count: int = 0
    row_version: int
    created_at: datetime
    updated_at: datetime


class LaneActorOut(BaseModel):
    """The record a lane stands for, as one reader may see it. `locked` marks one the reader may not view, and then
    nothing else is given."""

    locked: bool = False
    type: str | None = None
    id: uuid.UUID | None = None
    type_label: str = ""
    code: str = ""
    name: str = ""
    #: Set for a record the organisation owns, so its code is shown qualified.
    organization_id: uuid.UUID | None = None


class LaneActorRef(BaseModel):
    """A record named as a lane's actor."""

    type: Literal["persona", "stakeholder", "stakeholder_group", "architecture_element"]
    id: uuid.UUID


class LaneActorUpdate(BaseModel):
    """Sets or, with no `actor`, clears a lane's actor."""

    actor: LaneActorRef | None


class LaneActorOptionsOut(BaseModel):
    """What a lane of this owner may name, by type label and code."""

    records: list[LaneActorOut] = Field(default_factory=list)


class LaneOut(BaseModel):
    """A pool or lane."""

    id: uuid.UUID
    name: str
    kind: str
    pool_id: uuid.UUID | None = None
    area_id: uuid.UUID | None = None
    position: int
    actor: LaneActorOut | None = None
    #: The stored reference, read by `views` to fill `actor`; never sent, because a reader may not be told of it.
    actor_ref: tuple[str, uuid.UUID] | None = Field(default=None, exclude=True)


class AreaOut(BaseModel):
    """An area of a service blueprint."""

    id: uuid.UUID
    name: str
    position: int
    line_above: bool
    line_label: str


class StageOut(BaseModel):
    """A stage of a service blueprint."""

    id: uuid.UUID
    name: str
    position: int


class FlowOut(BaseModel):
    """An explicit connection between two steps."""

    id: uuid.UUID
    source_step_id: uuid.UUID
    target_step_id: uuid.UUID
    flow_kind: str
    label: str


class ImpliedFlowOut(BaseModel):
    """A connection the outline implies between two consecutive steps: `sequence` within a pool, `message` across pools."""

    source_step_id: uuid.UUID
    target_step_id: uuid.UUID
    flow_kind: str


class StepOut(ProjectScopedRow):
    """A step, with where it is set and where it sits once the outline is read.

    `lane_id` and `stage_id` are the step's own choice (`None` continues the previous step's); the `effective_*` ids and
    the names are what applies.
    """

    id: uuid.UUID
    project_id: uuid.UUID | None
    organization_id: uuid.UUID | None
    unique_code: str
    name: str
    description: str
    step_type: str
    #: What an event does to the flow where the order cannot say (`FlowRole`); `automatic` for a step that is not an event.
    flow_role: str = FlowRole.AUTOMATIC.value
    #: How an event is drawn (`DrawnEvent`), derived from its connections on every read; `None` for a step that is not an event.
    event_look: str | None = None
    parent_step_id: uuid.UUID | None = None
    position: int
    depth: int = 0
    has_children: bool = False
    #: The step's place in the outline (`2.1`), derived on every read and never stored.
    number: str = ""
    lane_id: uuid.UUID | None
    stage_id: uuid.UUID | None = None
    effective_pool_id: uuid.UUID | None = None
    effective_lane_id: uuid.UUID | None = None
    effective_area_id: uuid.UUID | None = None
    effective_stage_id: uuid.UUID | None = None
    pool_name: str | None = None
    lane_name: str | None = None
    area_name: str | None = None
    stage_name: str | None = None
    bpmn_x: int | None = None
    bpmn_y: int | None = None
    call: CallRef | None = None
    #: The workflow the step calls, read by `views` to fill `call`; never sent, because a reader may not be told of it.
    call_target_id: uuid.UUID | None = Field(default=None, exclude=True)
    workflow_id: uuid.UUID
    workflow_code: str
    workflow_title: str
    row_version: int
    created_at: datetime
    updated_at: datetime


class ContentOut(BaseModel):
    """What a workflow holds: its one set of steps with the pools, lanes, areas, stages and connections around them."""

    workflow_id: uuid.UUID
    #: The workflow's `LaneLabel`, so a drawing can write its lanes.
    lane_label: str = "name"
    #: The workflow's `LineNames`, so a service blueprint can write the names of its lines.
    line_names: str = "header"
    connection_routing: str = "merge"
    boundary_symbol: str = "cross"
    boundary_position: str = "on_edge"
    hidden_views: list[str] = Field(default_factory=list)
    #: The places of the shapes of the BPMN view that no record holds (`drawing_places`).
    drawing_places: dict[str, dict[str, Any]] = Field(default_factory=dict)
    lanes: list[LaneOut] = Field(default_factory=list)
    areas: list[AreaOut] = Field(default_factory=list)
    stages: list[StageOut] = Field(default_factory=list)
    #: In outline order, a parent before its children.
    steps: list[StepOut] = Field(default_factory=list)
    flows: list[FlowOut] = Field(default_factory=list)
    implied_flows: list[ImpliedFlowOut] = Field(default_factory=list)
    used_by: UsedByOut = Field(default_factory=UsedByOut)


class OutlineNode(BaseModel):
    """A step of the outline with its children."""

    step: StepOut
    children: list[OutlineNode] = Field(default_factory=list)


class OutlineOut(BaseModel):
    """The outline as a tree, with the connections that apply to it."""

    workflow_id: uuid.UUID
    nodes: list[OutlineNode] = Field(default_factory=list)
    flows: list[FlowOut] = Field(default_factory=list)
    implied_flows: list[ImpliedFlowOut] = Field(default_factory=list)


class MarkerRecordOut(BaseModel):
    """A linked record named on a step."""

    id: uuid.UUID
    unique_code: str
    project_id: uuid.UUID | None = None
    organization_id: uuid.UUID | None = None
    #: The code of its project, when that is not the project being viewed.
    from_project_code: str | None = None


class MarkerOut(BaseModel):
    """What marks a step on a service blueprint: the Pain Points it is linked to that the caller may see, and its
    tags."""

    step_id: uuid.UUID
    pain_points: list[MarkerRecordOut] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class RevisionOut(BaseModel):
    """A revision of an active workflow that is pending: the version still served and which content is shown."""

    active_version_no: int
    showing: Literal["draft", "active"]


class WorkflowDetailOut(WorkflowOut):
    """A workflow with its steps and what the caller may do with its state."""

    content: ContentOut
    approval_required: bool = False
    allowed_next_statuses: list[str] = Field(default_factory=list)
    return_needs_comment: bool = False
    revision: RevisionOut | None = None
    #: Whether the review it is in is guarded, and whether it changed since it was submitted (guarded reviews only).
    review_guarded: bool = False
    changed_since_submission: bool = False
    #: For an organisation workflow, the project workflow it was published from; for a project workflow, its
    #: organisation copies.
    published_from: WorkflowRef | None = None
    published_copies: list[WorkflowRef] = Field(default_factory=list)
    #: The proposals drawn up from this workflow that the caller may open, in code order.
    proposals: list[ProposalOut] = Field(default_factory=list)
    #: Whether the caller is offered the adoption of this workflow (an active proposal they may adopt).
    can_adopt: bool = False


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
    #: For a copy a publish made: the project workflow and the version of it that was published.
    source: WorkflowRef | None = None
    source_version_no: int | None = None


class VersionDetailOut(VersionOut):
    """A kept copy with its content."""

    title: str
    purpose: str
    description: str
    perspective: str
    default_failure_description: str = ""
    default_failure_step_id: uuid.UUID | None = None
    content: ContentOut


class PublishCallOut(BaseModel):
    """A call an organisation copy cannot keep: the step, what it calls, and the organisation workflow that could stand
    for it."""

    step_id: uuid.UUID
    step_code: str
    step_name: str
    call: CallRef
    organization_copy: WorkflowRef | None = None


class PublishTargetOut(BaseModel):
    """The organisation copy that publishing again would replace."""

    id: uuid.UUID
    organization_id: uuid.UUID
    unique_code: str
    title: str
    status: str
    row_version: int
    changed_since_publish: bool
    versions_since_publish: int
    #: Codes of its steps that have links or comments and are not in the content to be published.
    removed_linked_steps: list[str] = Field(default_factory=list)


class PublishActorOut(BaseModel):
    """A lane whose actor the organisation copy cannot keep."""

    lane_name: str
    actor: LaneActorOut


class PublishPreviewOut(BaseModel):
    """What publishing a project workflow would do."""

    row_version: int
    source: PublishSource
    sources: list[PublishSource]
    lanes: int
    areas: int
    stages: int
    steps: int
    flows: int
    #: The names of the attached pictures that would be copied.
    pictures: list[str] = Field(default_factory=list)
    calls: list[PublishCallOut] = Field(default_factory=list)
    cleared_actors: list[PublishActorOut] = Field(default_factory=list)
    target: PublishTargetOut | None = None


class PublishRequest(BaseModel):
    """A confirmed publish, quoting the versions the preview showed."""

    source: PublishSource
    #: `update` replaces the content of the organisation copy; `new` makes a copy of its own.
    mode: Literal["update", "new"]
    row_version: int
    target_row_version: int | None = None
    #: What to do with each call in the preview, by its step id: call the organisation copy, or publish a plain step.
    calls: dict[uuid.UUID, Literal["organization", "task"]] = Field(default_factory=dict, max_length=MAX_STEPS)
    removed_steps: Literal["delete", "keep"] | None = None


class FlowProblemOut(BaseModel):
    """One thing the flow check found. An `error` blocks submitting and activating; a `warning` does not."""

    severity: Literal["error", "warning"]
    code: str
    message: str
    step_id: uuid.UUID | None = None
    step_code: str | None = None


class FlowCheckOut(BaseModel):
    """The result of the flow check."""

    error_count: int
    warning_count: int
    problems: list[FlowProblemOut] = Field(default_factory=list)


class ProjectContentSettingsOut(BaseModel):
    """What steps a project's workflows need, and where that comes from."""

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


class ProjectReviewSettingsOut(BaseModel):
    """Whether a project's reviews are guarded, and where that comes from."""

    review_guard: bool
    source: Literal["project", "parent_project", "organization", "default"]
    own_review_guard: bool | None
    organization_default: bool
    locked: bool


class ProjectReviewSettingsUpdate(BaseModel):
    """A project's own choice; null inherits."""

    review_guard: bool | None


class OrgReviewSettingsOut(BaseModel):
    """The organisation's default and whether projects are bound by it."""

    review_guard: bool
    locked: bool


class OrgReviewSettingsUpdate(BaseModel):
    """The organisation's default and whether projects are bound by it."""

    review_guard: bool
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
    publish_workflows: bool = False


class DeriveRequest(BaseModel):
    """A proposal to draw up from a workflow. The proposal belongs to where the request is made."""

    source_workflow_id: uuid.UUID
    #: The proposal's title; omitted, it is the source's title with " (proposed)".
    title: str | None = _OPTIONAL_NAME
    #: Which content of the source to copy: the approved version (the default) or the draft revision.
    source: PublishSource | None = None


class BpmnImportRequest(BaseModel):
    """A BPMN 2.0 file to read (a preview) or to make into a new draft workflow."""

    xml: str = Field(min_length=1, max_length=MAX_BPMN_BYTES)
    #: The new workflow's title; omitted, the file's own name for the process is used.
    title: str | None = _OPTIONAL_NAME


class DroppedOut(BaseModel):
    """One kind of content of the file that a workflow has no field for, with how many there are."""

    kind: str
    count: int


class BpmnImportPreview(BaseModel):
    """What importing a BPMN file would create, and what it would leave out."""

    title: str
    pools: int
    lanes: int
    steps: int
    #: Connections stored as explicit connections, and those the order of the steps implies.
    connections: int
    implied_connections: int
    dropped: list[DroppedOut] = Field(default_factory=list)
    #: Whether the file carried drawn positions, which are not kept (the picture is laid out again).
    positions_discarded: bool = False
    warnings: list[str] = Field(default_factory=list)


class AdoptPreviewOut(BaseModel):
    """What adopting a proposal would do and what stops it."""

    row_version: int
    #: The current workflow the proposal was derived from, when there is one the caller may open.
    previous: WorkflowRef | None = None
    previous_status: str | None = None
    #: Whether the previous current workflow can be archived with the adoption: it is current, belongs to the same
    #: project or organisation and is not archived already.
    can_archive_previous: bool = False
    #: What stops the previous workflow being archived: the steps that call it.
    archive_blocked_by: UsedByOut | None = None
    #: Proposed workflows the proposal calls; a current workflow cannot call one, so each stops the adoption.
    proposed_calls: list[WorkflowRef] = Field(default_factory=list)


class AdoptRequest(BaseModel):
    """An adoption, quoting the version of the proposal the preview was made from."""

    row_version: int
    #: Archive the previous current workflow in the same change.
    archive_previous: bool = False
    comment: str = Field(default="", max_length=COMMENT_MAX)


class RelatedStepRef(BaseModel):
    """A step of a workflow, named by a row of related records."""

    id: uuid.UUID
    unique_code: str
    name: str


class AddressedByOut(BaseModel):
    """What a proposal already has an Addresses link to a record from: the proposal itself, or one of its steps."""

    kind: Literal["workflow", "step"]
    id: uuid.UUID
    unique_code: str
    name: str | None = None


class RelatedRecordOut(BaseModel):
    """A record linked to a workflow or to one of its steps."""

    type: str
    type_label: str
    id: uuid.UUID
    code: str
    title: str
    project_id: uuid.UUID | None = None
    organization_id: uuid.UUID | None = None
    from_project_code: str | None = None
    #: What the record is to the workflow or step, as the link type reads from the record.
    link_label: str
    #: The step the link is on, or `None` for a link to the whole workflow.
    on_step: RelatedStepRef | None = None
    #: Where the proposal already addresses the record (always empty when listing a workflow's own links).
    addressed_by: list[AddressedByOut] = Field(default_factory=list)


class RelatedTypeOut(BaseModel):
    """How many related records there are of one type."""

    type: str
    label: str
    count: int


class RelatedRecordsOut(BaseModel):
    """The records linked to a workflow (a proposal's source) and its steps that the caller may open."""

    source: WorkflowRef | None = None
    types: list[RelatedTypeOut] = Field(default_factory=list)
    records: list[RelatedRecordOut] = Field(default_factory=list)


class AddressesRequest(BaseModel):
    """A link, made on request, from a proposal or one of its steps to a Pain Point or Risk it addresses."""

    record_type: str = Field(min_length=1, max_length=40)
    record_id: uuid.UUID
    step_id: uuid.UUID | None = None


OutlineNode.model_rebuild()
