/**
 * Module: modules/workflow_capture/types
 *
 * The shapes of the Workflow Capture API (`backend/app/modules/workflow_capture/schemas.py`) and the label maps of its
 * closed vocabularies (`enums.py`), which every place that shows one of these values reads.
 */
import type { ProjectScopedRow } from "../../api/projectScope";
import type { Principal, PrincipalRef } from "../../api/types";

export type WorkflowStatus = "draft" | "in_review" | "active" | "archived";
export type Perspective = "current" | "proposed";
export type DiagramKind = "written" | "bpmn" | "service_blueprint";
export type StepType =
  | "task" | "user_task" | "service_task" | "manual_task" | "send_task" | "receive_task" | "script_task"
  | "business_rule_task" | "start_event" | "intermediate_event" | "end_event"
  | "exclusive_gateway" | "parallel_gateway" | "inclusive_gateway" | "event_based_gateway" | "complex_gateway"
  | "call_activity" | "sub_process" | "transaction" | "adhoc_sub_process" | "data_object" | "annotation"
  | "blueprint_step";
export type LaneKind = "pool" | "lane";
/** What a drawing writes on a lane that has an actor. */
export type LaneLabel = "name" | "name_and_actor" | "actor";

export const LANE_LABEL_LABEL: Record<LaneLabel, string> = {
  name: "Lane name", name_and_actor: "Lane name and actor", actor: "Actor",
};

/** The kinds of record a lane may stand for. */
export type ActorType = "persona" | "stakeholder" | "stakeholder_group" | "architecture_element";

/** The record a lane stands for. A `locked` one is not available to the viewer, and the rest is then empty. */
export interface LaneActor {
  locked: boolean;
  type: ActorType | null;
  id: string | null;
  type_label: string;
  code: string;
  name: string;
  /** Set for a record the organisation owns. */
  organization_id: string | null;
}
/** Which part of a service blueprint a lane belongs to, from the top of the grid to the bottom. */
export type BlueprintArea =
  | "physical_evidence" | "customer_actions" | "frontstage_actions" | "backstage_actions" | "support_processes";

export const BLUEPRINT_AREA_LABEL: Record<BlueprintArea, string> = {
  physical_evidence: "Physical evidence", customer_actions: "Customer actions", frontstage_actions: "Frontstage actions",
  backstage_actions: "Backstage actions", support_processes: "Support processes",
};
export type FlowKind = "sequence" | "message" | "association" | "failure";

export const WORKFLOW_STATUS_LABEL: Record<WorkflowStatus, string> = {
  draft: "Draft", in_review: "In review", active: "Active", archived: "Archived",
};

export const WORKFLOW_STATUS_DESCRIPTION: Record<WorkflowStatus, string> = {
  draft: "Being written.",
  in_review: "Submitted and waiting for an approver.",
  active: "Agreed and in use. A change to it starts a draft revision.",
  archived: "Kept for the record and no longer used.",
};

export type VersionEvent =
  | "saved" | "submitted" | "withdrawn" | "returned" | "activated" | "archived" | "reinstated" | "before_restore"
  | "discarded" | "before_conversion" | "published" | "published_from_project" | "before_republish" | "derived"
  | "adopted";

export const VERSION_EVENT_LABEL: Record<VersionEvent, string> = {
  saved: "Saved", submitted: "Submitted for review", withdrawn: "Withdrawn", returned: "Returned to draft",
  activated: "Activated", archived: "Archived", reinstated: "Reinstated", before_restore: "Before a restore",
  discarded: "Discarded revision", before_conversion: "Before conversion to BPMN",
  published: "Published to organisation", published_from_project: "Published from a project",
  before_republish: "Before publishing again", derived: "Derived from a workflow", adopted: "Adopted as current",
};

/** Where a project's approval setting comes from. */
export type ApprovalSource = "project" | "parent_project" | "organization" | "default" | "policy";

export const APPROVAL_SOURCE_LABEL: Record<ApprovalSource, string> = {
  project: "this project", parent_project: "the parent project", organization: "the organisation",
  default: "the default", policy: "the approval policy",
};

export const APPROVAL_REQUIRED_LABEL = { required: "Approval required", not_required: "Approval not required" } as const;

export const WORKFLOW_STATUS_TONE: Record<WorkflowStatus, "info" | "accent" | "muted"> = {
  draft: "info", in_review: "info", active: "accent", archived: "muted",
};

export const PERSPECTIVE_LABEL: Record<Perspective, string> = { current: "Current", proposed: "Proposed" };

export const DIAGRAM_KIND_LABEL: Record<DiagramKind, string> = {
  written: "Written", bpmn: "BPMN", service_blueprint: "Service blueprint",
};

export const STEP_TYPE_LABEL: Record<StepType, string> = {
  task: "Task", user_task: "User task", service_task: "Service task", manual_task: "Manual task", send_task: "Send task",
  receive_task: "Receive task", script_task: "Script task", business_rule_task: "Business rule task",
  start_event: "Start event", intermediate_event: "Intermediate event", end_event: "End event",
  exclusive_gateway: "Exclusive gateway", parallel_gateway: "Parallel gateway", inclusive_gateway: "Inclusive gateway",
  event_based_gateway: "Event-based gateway", complex_gateway: "Complex gateway", call_activity: "Call activity",
  sub_process: "Sub-process", transaction: "Transaction", adhoc_sub_process: "Ad-hoc sub-process",
  data_object: "Data object", annotation: "Annotation", blueprint_step: "Blueprint step",
};

export const LANE_KIND_LABEL: Record<LaneKind, string> = { pool: "Pool", lane: "Lane" };

export const FLOW_KIND_LABEL: Record<FlowKind, string> = {
  sequence: "Sequence", message: "Message", association: "Association", failure: "Failure",
};

/** The step types an outline of a diagram of this kind offers: a blueprint cell belongs to a service blueprint only. */
export function stepTypesFor(kind: DiagramKind): StepType[] {
  const all = Object.keys(STEP_TYPE_LABEL) as StepType[];
  return kind === "service_blueprint" ? ["blueprint_step"] : all.filter((type) => type !== "blueprint_step");
}

/** What diagrams a workflow needs before it may be submitted or activated. */
export type ContentRule = "optional" | "no_empty_diagrams" | "diagram_required";

export const CONTENT_RULE_LABEL: Record<ContentRule, string> = {
  optional: "Not required", no_empty_diagrams: "No empty diagrams", diagram_required: "A diagram with steps required",
};

export type FlowSeverity = "error" | "warning";

export const FLOW_SEVERITY_LABEL: Record<FlowSeverity, string> = { error: "Error", warning: "Warning" };

/** One thing the flow check found. */
export interface FlowProblem {
  severity: FlowSeverity;
  code: string;
  message: string;
  diagram_id: string | null;
  step_id: string | null;
  step_code: string | null;
}

export interface FlowCheck {
  error_count: number;
  warning_count: number;
  problems: FlowProblem[];
}

/** The longest name or title, and long text, the API accepts. */
export const NAME_MAX = 200;
export const TEXT_MAX = 20000;

/**
 * Another workflow a record names; `locked` means the viewer cannot open it, so only its id is given.
 * `from_project_code` is the code of the project that owns it, absent for the organisation's.
 */
export interface WorkflowRef {
  id: string;
  locked: boolean;
  unique_code: string | null;
  title: string | null;
  project_id: string | null;
  organization_id: string | null;
  from_project_code?: string | null;
}

/** The diagram a step calls; `locked` means the viewer cannot open it, so nothing about it is given. */
export interface CallRef {
  locked: boolean;
  diagram_id: string | null;
  diagram_name: string | null;
  workflow_id: string | null;
  unique_code: string | null;
  title: string | null;
  project_id: string | null;
  organization_id: string | null;
  status: WorkflowStatus | null;
  from_project_code?: string | null;
}

/** A workflow with the diagrams of it a step may call. */
export interface CallTarget {
  workflow_id: string;
  unique_code: string;
  title: string;
  project_id: string | null;
  organization_id: string | null;
  status: WorkflowStatus;
  diagrams: { id: string; name: string; kind: DiagramKind; is_primary: boolean }[];
  from_project_code?: string | null;
}

/** A step that calls a diagram. */
export interface Caller {
  workflow_id: string;
  unique_code: string;
  title: string;
  project_id: string | null;
  organization_id: string | null;
  diagram_id: string;
  step_id: string;
  step_code: string;
  step_name: string;
  target_diagram_id: string;
  from_project_code?: string | null;
}

/** The callers the viewer may be told about, and how many more there are. */
export interface UsedBy {
  callers: Caller[];
  hidden: number;
}

/** Which content of a project workflow is published to the organisation. */
export type PublishSource = "approved" | "draft";

export const PUBLISH_SOURCE_LABEL: Record<PublishSource, string> = {
  approved: "Approved content", draft: "Draft content",
};

/** Whether publishing replaces the content of the organisation copy or makes another one. */
export type PublishMode = "update" | "new";

export const PUBLISH_MODE_LABEL: Record<PublishMode, string> = {
  update: "Update the organisation copy", new: "Create a new organisation workflow",
};

/** What an organisation copy does with a call it cannot keep. */
export type PublishCallChoice = "organization" | "task";

export const PUBLISH_CALL_CHOICE_LABEL: Record<PublishCallChoice, string> = {
  organization: "Call the organisation copy", task: "Publish without the call",
};

/** A call an organisation copy cannot keep. */
export interface PublishCall {
  step_id: string;
  step_code: string;
  step_name: string;
  diagram_name: string;
  call: CallRef;
  organization_copy: WorkflowRef | null;
  organization_diagram_name: string | null;
}

/** The organisation copy that publishing again would replace. */
export interface PublishTarget {
  id: string;
  organization_id: string;
  unique_code: string;
  title: string;
  status: WorkflowStatus;
  row_version: number;
  changed_since_publish: boolean;
  versions_since_publish: number;
  /** Codes of its steps with links or comments that are not in the content to be published. */
  removed_linked_steps: string[];
}

/** What publishing a project workflow would do. */
export interface PublishPreview {
  row_version: number;
  source: PublishSource;
  sources: PublishSource[];
  diagrams: number;
  lanes: number;
  stages: number;
  steps: number;
  flows: number;
  /** The names of the attached pictures that would be copied. */
  pictures: string[];
  calls: PublishCall[];
  /** The lanes whose actor belongs to the project, which the copy leaves out. */
  cleared_actors: { diagram_name: string; lane_name: string; actor: LaneActor }[];
  target: PublishTarget | null;
}

export interface PublishValues {
  source: PublishSource;
  mode: PublishMode;
  row_version: number;
  target_row_version: number | null;
  /** `{step id: choice}` for every call in the preview. */
  calls: Record<string, PublishCallChoice>;
  removed_steps: "keep" | "delete" | null;
}

export interface Workflow extends ProjectScopedRow {
  id: string;
  project_id: string | null;
  organization_id: string | null;
  unique_code: string;
  title: string;
  purpose: string;
  description: string;
  /** What happens when an activity with no failure path of its own fails. */
  default_failure_description: string;
  /** The step that handles such a failure. */
  default_failure_step_id: string | null;
  perspective: Perspective;
  /** When a proposal was adopted as the current workflow (UTC instant), otherwise null. */
  adopted_at: string | null;
  lane_label: LaneLabel;
  derived_from: WorkflowRef | null;
  status: WorkflowStatus;
  /** An active version is still served while a draft revision of it is being written. */
  has_pending_revision: boolean;
  owner: Principal | null;
  diagram_count: number;
  step_count: number;
  row_version: number;
  created_at: string;
  updated_at: string;
}

export interface Lane {
  id: string;
  name: string;
  kind: LaneKind;
  position: number;
  /** The element of a BPMN diagram's document that draws it. */
  diagram_element_id: string | null;
  /** The part of a service blueprint the lane is in; null on any other diagram. */
  area: BlueprintArea | null;
  /** The record the lane stands for. */
  actor: LaneActor | null;
}

/** A named column of a service blueprint. */
export interface Stage {
  id: string;
  name: string;
  position: number;
}

export interface Flow {
  id: string;
  source_step_id: string;
  target_step_id: string;
  flow_kind: FlowKind;
  label: string;
  /** The element of a BPMN diagram's document that draws it. */
  diagram_element_id: string | null;
}

export interface Step extends ProjectScopedRow {
  id: string;
  project_id: string | null;
  organization_id: string | null;
  unique_code: string;
  name: string;
  description: string;
  step_type: StepType;
  position: number;
  lane_id: string | null;
  lane_name: string | null;
  /** The column of a service blueprint the step is in. */
  stage_id: string | null;
  stage_name: string | null;
  diagram_id: string;
  diagram_name: string;
  workflow_id: string;
  workflow_code: string;
  workflow_title: string;
  /** The element of a BPMN diagram's document that draws the step; null when it is not on the drawing. */
  diagram_element_id: string | null;
  /** The diagram the step calls. */
  call: CallRef | null;
  row_version: number;
  created_at: string;
  updated_at: string;
}

export interface Diagram {
  id: string;
  workflow_id: string;
  name: string;
  kind: DiagramKind;
  position: number;
  is_primary: boolean;
  row_version: number;
  lane_label: LaneLabel;
  lanes: Lane[];
  stages: Stage[];
  steps: Step[];
  flows: Flow[];
  /** The steps elsewhere that call this diagram. */
  used_by: UsedBy;
}

/** A linked record named on a step of a service blueprint. */
export interface MarkerRecord {
  id: string;
  unique_code: string;
  project_id: string | null;
  organization_id: string | null;
  /** Its project's code, when that is not the project being viewed. */
  from_project_code?: string | null;
}

/** What marks a step on a service blueprint. */
export interface Marker {
  step_id: string;
  pain_points: MarkerRecord[];
  tags: string[];
}

export interface Blueprint {
  diagram: Diagram;
  markers: Marker[];
  /** The id of each record a save created, by the `ref` the save named it with. */
  ids: Record<string, string>;
}

/** The whole of a service blueprint. A `ref` is a record's id, or any other text for one to be created. */
export interface BlueprintSave {
  row_version: number;
  lanes: { ref: string; name: string; area: BlueprintArea }[];
  stages: { ref: string; name: string }[];
  steps: { ref: string; name: string; description: string; lane_ref: string | null; stage_ref: string | null }[];
  flows: { ref: string; source_ref: string; target_ref: string; flow_kind: FlowKind; label: string }[];
  linked_steps: "keep" | "delete" | null;
}

export type RevisionView = "draft" | "active";

/** A BPMN diagram with its BPMN 2.0 document. */
export interface Drawing {
  diagram: Diagram;
  xml: string;
  /** What an import could not carry over. */
  warnings?: string[];
}

/** The drawing made of a written diagram, with the elements that stand for its steps and lanes. */
export interface DrawingConvert {
  row_version: number;
  xml: string;
  /** `{element id: step id}`. */
  placed: Record<string, string>;
  /** `{element id: lane id}`. */
  placed_lanes: Record<string, string>;
}

/** The files a BPMN diagram downloads as from the server. */
export type DiagramFileFormat = "bpmn" | "svg";

export interface DrawingSave {
  row_version: number;
  xml: string;
  /** What happens to steps with links or comments that are no longer drawn. */
  linked_steps: "keep" | "delete" | null;
  /** `{element id: step id}` of steps put back on the drawing. */
  placed: Record<string, string>;
}

/** A workflow drawn up from another one, with where it stands. */
export interface Proposal extends WorkflowRef {
  status: WorkflowStatus | null;
  perspective: Perspective | null;
  adopted_at: string | null;
}

/** What adopting a proposal would do and what stops it. */
export interface AdoptPreview {
  row_version: number;
  previous: WorkflowRef | null;
  previous_status: WorkflowStatus | null;
  /** The previous current workflow may be archived with the adoption. */
  can_archive_previous: boolean;
  /** The steps that call the previous workflow's diagrams, which stop it being archived. */
  archive_blocked_by: UsedBy | null;
  /** Proposed workflows the proposal calls; each stops the adoption. */
  proposed_calls: WorkflowRef[];
}

export interface AdoptValues {
  row_version: number;
  archive_previous: boolean;
  comment: string;
}

export interface DeriveValues {
  source_workflow_id: string;
  title?: string;
  source?: PublishSource;
}

/** The kinds of record a proposal can be marked as addressing. */
export type AddressedType = "pain_point" | "risk";

export const ADDRESSABLE_TYPES: readonly AddressedType[] = ["pain_point", "risk"];

/** Where a proposal already addresses a record: the proposal itself or one of its steps. */
export interface AddressedBy {
  kind: "workflow" | "step";
  id: string;
  unique_code: string;
  name: string | null;
}

/** A record linked to a workflow or to one of its steps. */
export interface RelatedRecord {
  type: string;
  type_label: string;
  id: string;
  code: string;
  title: string;
  project_id: string | null;
  organization_id: string | null;
  from_project_code: string | null;
  /** What the record is to the workflow or step, read from the record. */
  link_label: string;
  /** The step the link is on; null for a link to the whole workflow. */
  on_step: { id: string; unique_code: string; name: string } | null;
  addressed_by: AddressedBy[];
}

export interface RelatedType {
  type: string;
  label: string;
  count: number;
}

export interface RelatedRecords {
  /** The workflow whose links are listed; null when it is not available to the viewer. */
  source: WorkflowRef | null;
  types: RelatedType[];
  records: RelatedRecord[];
}

export interface WorkflowDetail extends Workflow {
  diagrams: Diagram[];
  /** The proposals drawn up from this workflow that the viewer may open. */
  proposals: Proposal[];
  /** The viewer may adopt this workflow as the current one. */
  can_adopt: boolean;
  approval_required: boolean;
  /** The states the viewer may move the workflow to. */
  allowed_next_statuses: WorkflowStatus[];
  /** Returning the workflow to draft needs a comment: someone else submitted it. */
  return_needs_comment: boolean;
  revision: { active_version_no: number; showing: RevisionView } | null;
  /** The review it is in is guarded, and (guarded reviews only) it changed since it was submitted. */
  review_guarded: boolean;
  changed_since_submission: boolean;
  /** For an organisation workflow, the project workflow it was published from. */
  published_from: WorkflowRef | null;
  /** For a project workflow, its organisation copies. */
  published_copies: WorkflowRef[];
}

export interface WorkflowVersion {
  id: string;
  version_no: number;
  event: VersionEvent;
  comment: string;
  created_by: Principal;
  created_at: string;
  /** The version still served while a revision is pending. */
  is_active: boolean;
  /** For a version a publish made: the project workflow and the version of it that was published. */
  source: WorkflowRef | null;
  source_version_no: number | null;
}

export interface WorkflowVersionDetail extends WorkflowVersion {
  title: string;
  purpose: string;
  description: string;
  default_failure_description: string;
  default_failure_step_id: string | null;
  perspective: Perspective;
  diagrams: Diagram[];
}

export interface WorkflowValues {
  title: string;
  purpose: string;
  description: string;
  default_failure_description: string;
  default_failure_step_id: string | null;
  perspective: Perspective;
  lane_label: LaneLabel;
  derived_from_workflow_id: string | null;
  owner: PrincipalRef | null;
}

export interface StepValues {
  name: string;
  description: string;
  step_type: StepType;
  lane_id: string | null;
  stage_id?: string | null;
  /** The diagram the step calls; absent leaves it as it is, null removes it. */
  called_diagram_id?: string | null;
}

export interface LaneValues {
  name: string;
  kind: LaneKind;
  /** Required for a lane of a service blueprint, absent on any other diagram. */
  area?: BlueprintArea;
}

export interface FlowValues {
  source_step_id: string;
  target_step_id: string;
  flow_kind: FlowKind;
  label: string;
}

export interface Capabilities {
  manage_workflows: boolean;
  manage_steps: boolean;
  approve_workflows: boolean;
  approval_required: boolean;
  /** The viewer may publish a project workflow to the organisation. */
  publish_workflows: boolean;
}

export interface ProjectApprovalSettings {
  approval_required: boolean;
  source: ApprovalSource;
  own_approval_required: boolean | null;
  organization_default: boolean;
  locked: boolean;
}

export interface OrgApprovalSettings {
  approval_required: boolean;
  locked: boolean;
}

export interface ProjectReviewSettings {
  review_guard: boolean;
  source: ApprovalSource;
  own_review_guard: boolean | null;
  organization_default: boolean;
  locked: boolean;
}

export interface OrgReviewSettings {
  review_guard: boolean;
  locked: boolean;
}

export const REVIEW_GUARD_LABEL = { guarded: "Guarded", not_guarded: "Not guarded" } as const;

export interface ProjectContentSettings {
  content_rule: ContentRule;
  source: ApprovalSource;
  own_content_rule: ContentRule | null;
  organization_default: ContentRule;
  locked: boolean;
}

export interface OrgContentSettings {
  content_rule: ContentRule;
  locked: boolean;
}

/** The fields `ScopedRecordCode` reads to qualify a code owned by the organisation. */
export function codeRecord(record: { unique_code: string; organization_id: string | null; from_project_code?: string | null }) {
  return {
    unique_code: record.unique_code,
    scope: record.organization_id ? "organization" : "project",
    organization_id: record.organization_id,
    from_project_code: record.from_project_code,
  };
}
