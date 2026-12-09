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

from app.modules.workflow_capture.bpmn_xml import MAX_CONTAINERS, MAX_ID, MAX_LINKS, MAX_NODES, MAX_XML_BYTES
from app.modules.workflow_capture.constants import COMMENT_MAX, NAME_MAX, TEXT_MAX
from app.modules.workflow_capture.enums import (
    BlueprintArea,
    ContentRule,
    DiagramKind,
    FlowKind,
    LaneKind,
    LaneLabel,
    Perspective,
    PublishSource,
    StepType,
    WorkflowStatus,
)
from app.schemas.principal import PrincipalOut, PrincipalRef
from app.schemas.project_scope import ProjectScopedRow

#: The most stages one service blueprint holds in a save.
MAX_STAGES = 100
#: The longest temporary or stored reference a blueprint save names a record by.
_REF_MAX = 64

_NAME = Field(min_length=1, max_length=NAME_MAX)
_OPTIONAL_NAME = Field(default=None, min_length=1, max_length=NAME_MAX)


class WorkflowCreate(BaseModel):
    """A new workflow. It starts as a draft; `activate` also activates it, where no approval is required."""

    title: str = _NAME
    purpose: str = Field(default="", max_length=TEXT_MAX)
    description: str = Field(default="", max_length=TEXT_MAX)
    perspective: Perspective = Perspective.CURRENT
    lane_label: LaneLabel = LaneLabel.NAME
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
    """A new pool or lane, added after the diagram's existing ones. A lane of a service blueprint names its area and is
    added after the existing lanes of that area."""

    name: str = _NAME
    kind: LaneKind = LaneKind.LANE
    area: BlueprintArea | None = None


class LaneUpdate(BaseModel):
    """Changes to a lane; an omitted field is unchanged."""

    name: str | None = _OPTIONAL_NAME
    kind: LaneKind | None = None
    area: BlueprintArea | None = None
    position: int | None = Field(default=None, ge=0)


class StageCreate(BaseModel):
    """A new stage of a service blueprint, added after the existing ones."""

    name: str = _NAME


class StageUpdate(BaseModel):
    """Changes to a stage; an omitted field is unchanged."""

    name: str | None = _OPTIONAL_NAME
    position: int | None = Field(default=None, ge=0)


class StepCreate(BaseModel):
    """A new step, added after the diagram's existing ones unless `position` is given."""

    name: str = _NAME
    description: str = Field(default="", max_length=TEXT_MAX)
    step_type: StepType = StepType.TASK
    lane_id: uuid.UUID | None = None
    stage_id: uuid.UUID | None = None
    position: int | None = Field(default=None, ge=0)
    called_diagram_id: uuid.UUID | None = None


class StepUpdate(BaseModel):
    """Changes to a step; an omitted field is unchanged."""

    row_version: int
    name: str | None = _OPTIONAL_NAME
    description: str | None = Field(default=None, max_length=TEXT_MAX)
    step_type: StepType | None = None
    lane_id: uuid.UUID | None = None
    stage_id: uuid.UUID | None = None
    position: int | None = Field(default=None, ge=0)
    called_diagram_id: uuid.UUID | None = None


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


_Ref = Annotated[str, Field(min_length=1, max_length=_REF_MAX)]


class BlueprintLaneIn(BaseModel):
    """A lane of a service blueprint as a save holds it."""

    ref: _Ref
    name: str = _NAME
    area: BlueprintArea


class BlueprintStageIn(BaseModel):
    """A stage of a service blueprint as a save holds it."""

    ref: _Ref
    name: str = _NAME


class BlueprintStepIn(BaseModel):
    """A step of a service blueprint as a save holds it. Without both a lane and a stage it is not on the grid."""

    ref: _Ref
    name: str = _NAME
    description: str = Field(default="", max_length=TEXT_MAX)
    lane_ref: _Ref | None = None
    stage_ref: _Ref | None = None


class BlueprintFlowIn(BaseModel):
    """A connection of a service blueprint as a save holds it."""

    ref: _Ref
    source_ref: _Ref
    target_ref: _Ref
    flow_kind: FlowKind = FlowKind.SEQUENCE
    label: str = Field(default="", max_length=NAME_MAX)


class BlueprintSave(BaseModel):
    """The whole of a service blueprint, quoting the diagram's `row_version`.

    A `ref` is the id of a record of the diagram, or any other text for one to be created. The order of each list is the
    order stored. `linked_steps` says what happens to steps with links or comments that the lists no longer hold.
    """

    row_version: int
    lanes: list[BlueprintLaneIn] = Field(default_factory=list, max_length=MAX_CONTAINERS)
    stages: list[BlueprintStageIn] = Field(default_factory=list, max_length=MAX_STAGES)
    steps: list[BlueprintStepIn] = Field(default_factory=list, max_length=MAX_NODES)
    flows: list[BlueprintFlowIn] = Field(default_factory=list, max_length=MAX_LINKS)
    linked_steps: Literal["delete", "keep"] | None = None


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
    """The diagram a step calls. `locked` means the caller cannot open it, so nothing about it is given."""

    locked: bool = False
    diagram_id: uuid.UUID | None = None
    diagram_name: str | None = None
    workflow_id: uuid.UUID | None = None
    unique_code: str | None = None
    title: str | None = None
    project_id: uuid.UUID | None = None
    organization_id: uuid.UUID | None = None
    status: str | None = None
    from_project_code: str | None = None


class CallTargetDiagram(BaseModel):
    """A diagram a step may call."""

    id: uuid.UUID
    name: str
    kind: str
    is_primary: bool


class CallTarget(BaseModel):
    """A workflow with the diagrams of it a step may call."""

    workflow_id: uuid.UUID
    unique_code: str
    title: str
    project_id: uuid.UUID | None
    organization_id: uuid.UUID | None
    status: str
    diagrams: list[CallTargetDiagram]
    from_project_code: str | None = None


class CallerOut(BaseModel):
    """A step that calls a diagram."""

    workflow_id: uuid.UUID
    unique_code: str
    title: str
    project_id: uuid.UUID | None
    organization_id: uuid.UUID | None
    diagram_id: uuid.UUID
    step_id: uuid.UUID
    step_code: str
    step_name: str
    target_diagram_id: uuid.UUID
    from_project_code: str | None = None


class UsedByOut(BaseModel):
    """What calls one or more diagrams: the callers the reader may be told about, and how many more there are."""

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
    default_failure_description: str = ""
    default_failure_step_id: uuid.UUID | None = None
    derived_from: WorkflowRef | None = None
    adopted_at: datetime | None = None
    status: str
    has_pending_revision: bool = False
    owner: PrincipalOut | None = None
    diagram_count: int = 0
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
    area: str | None = None
    position: int
    diagram_element_id: str | None = None
    actor: LaneActorOut | None = None
    #: The stored reference, read by `views` to fill `actor`; never sent, because a reader may not be told of it.
    actor_ref: tuple[str, uuid.UUID] | None = Field(default=None, exclude=True)


class StageOut(BaseModel):
    """A stage of a service blueprint."""

    id: uuid.UUID
    name: str
    position: int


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
    stage_id: uuid.UUID | None = None
    stage_name: str | None = None
    diagram_element_id: str | None = None
    diagram_id: uuid.UUID
    diagram_name: str
    call: CallRef | None = None
    #: The diagram the step calls, read by `views` to fill `call`; never sent, because a reader may not be told of it.
    call_target_id: uuid.UUID | None = Field(default=None, exclude=True)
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
    #: The workflow's `LaneLabel`, so a drawing of this diagram alone can write its lanes.
    lane_label: str = "name"
    lanes: list[LaneOut] = Field(default_factory=list)
    stages: list[StageOut] = Field(default_factory=list)
    steps: list[StepOut] = Field(default_factory=list)
    flows: list[FlowOut] = Field(default_factory=list)
    used_by: UsedByOut = Field(default_factory=UsedByOut)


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


class BlueprintOut(BaseModel):
    """A service blueprint with what marks its steps. `row_version` of the diagram is 0 for the version still served.
    `ids` of a save gives the id of each record it created, by the `ref` the save named it with."""

    diagram: DiagramOut
    markers: list[MarkerOut] = Field(default_factory=list)
    ids: dict[str, uuid.UUID] = Field(default_factory=dict)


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
    diagrams: list[DiagramOut] = Field(default_factory=list)


class PublishCallOut(BaseModel):
    """A call an organisation copy cannot keep: the step, what it calls, and the organisation diagram that could stand
    for it."""

    step_id: uuid.UUID
    step_code: str
    step_name: str
    diagram_name: str
    call: CallRef
    organization_copy: WorkflowRef | None = None
    organization_diagram_name: str | None = None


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

    diagram_name: str
    lane_name: str
    actor: LaneActorOut


class PublishPreviewOut(BaseModel):
    """What publishing a project workflow would do."""

    row_version: int
    source: PublishSource
    sources: list[PublishSource]
    diagrams: int
    lanes: int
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
    calls: dict[uuid.UUID, Literal["organization", "task"]] = Field(default_factory=dict, max_length=MAX_NODES)
    removed_steps: Literal["delete", "keep"] | None = None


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


class AdoptPreviewOut(BaseModel):
    """What adopting a proposal would do and what stops it."""

    row_version: int
    #: The current workflow the proposal was derived from, when there is one the caller may open.
    previous: WorkflowRef | None = None
    previous_status: str | None = None
    #: Whether the previous current workflow can be archived with the adoption: it is current, belongs to the same
    #: project or organisation and is not archived already.
    can_archive_previous: bool = False
    #: What stops the previous workflow being archived: the steps that call its diagrams.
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
