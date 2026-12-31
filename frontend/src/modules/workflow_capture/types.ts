/**
 * Module: modules/workflow_capture/types
 *
 * The shapes of the Workflow Capture API (`backend/app/modules/workflow_capture/schemas.py`) and the label maps of its
 * closed vocabularies (`enums.py`), which every place that shows one of these values reads.
 */
import type { ProjectScopedRow } from "../../api/projectScope";
import type { Principal, PrincipalRef } from "../../api/types";
import type { DrawingPlace } from "./drawingPlaces";

export type WorkflowStatus = "draft" | "under_review" | "approved" | "withdrawn" | "abandoned";
/** The three ways of looking at a workflow's one set of steps. */
export type ViewKind = "outline" | "bpmn" | "blueprint";
export const VIEW_KINDS: readonly ViewKind[] = ["outline", "bpmn", "blueprint"];
export const VIEW_KIND_LABEL: Record<ViewKind, string> = { outline: "Outline", bpmn: "BPMN", blueprint: "Service blueprint" };
export type StepType =
  | "task" | "user_task" | "service_task" | "manual_task" | "send_task" | "receive_task" | "script_task"
  | "business_rule_task" | "event"
  | "exclusive_gateway" | "parallel_gateway" | "inclusive_gateway" | "event_based_gateway" | "complex_gateway"
  | "transaction" | "adhoc_sub_process" | "data_object" | "annotation";
/**
 * What an event does to the flow where the outline cannot say: `automatic` follows the order, `start` begins the flow here
 * (a further entry of its process) and `end` ends it here wherever the event stands. It applies to an event only.
 */
export type FlowRole = "automatic" | "start" | "end";

export const FLOW_ROLES: readonly FlowRole[] = ["automatic", "start", "end"];

export const FLOW_ROLE_LABEL: Record<FlowRole, string> = {
  automatic: "Automatic", start: "Starts the flow here", end: "Ends the flow here",
};

/**
 * What an event waits for or what causes it: `none`, a message or input, a timer or a condition. It is a marker inside the
 * event's symbol and never changes how the event is drawn (`EventLook`). It applies to an event only.
 */
export type EventTrigger = "none" | "message" | "timer" | "condition";

export const EVENT_TRIGGERS: readonly EventTrigger[] = ["none", "message", "timer", "condition"];

export const EVENT_TRIGGER_LABEL: Record<EventTrigger, string> = {
  none: "None", message: "Message or input", timer: "Timer", condition: "Condition",
};

/** How an event is drawn, derived from its connections on every read and never stored. */
export type EventLook = "start" | "intermediate" | "end";

export const EVENT_LOOK_LABEL: Record<EventLook, string> = {
  start: "Start event", intermediate: "Intermediate event", end: "End event",
};

export type LaneKind = "pool" | "lane";
/** What a drawing writes on a lane that has an actor. */
export type LaneLabel = "name" | "name_and_actor" | "actor";

export const LANE_LABEL_LABEL: Record<LaneLabel, string> = {
  name: "Lane name", name_and_actor: "Lane name and actor", actor: "Actor",
};

/** Where the service blueprint writes the names of its three lines. */
export type LineNames = "header" | "right" | "hidden";

export const LINE_NAMES_LABEL: Record<LineNames, string> = { header: "Header column", right: "Right edge", hidden: "Hidden" };

/** How connections share a side of a shape: `merge` lets those that leave or arrive together share a point and a stretch of line. */
export type ConnectionRouting = "merge" | "separate";

export const CONNECTION_ROUTING_LABEL: Record<ConnectionRouting, string> = { merge: "Merge", separate: "Separate" };

/** The mark an error boundary event is drawn with. */
export type BoundarySymbol = "cross" | "bolt" | "exclamation";

export const BOUNDARY_SYMBOL_LABEL: Record<BoundarySymbol, string> = { cross: "Cross", bolt: "Lightning bolt", exclamation: "Exclamation mark" };

/** Where an error boundary event is drawn: centred on the edge of its activity, or wholly outside it. */
export type BoundaryPosition = "on_edge" | "outside";

export const BOUNDARY_POSITION_LABEL: Record<BoundaryPosition, string> = { on_edge: "On the edge", outside: "Outside the edge" };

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
export type FlowKind = "sequence" | "message" | "association" | "failure";

export const WORKFLOW_STATUS_LABEL: Record<WorkflowStatus, string> = {
  draft: "Draft", under_review: "Under review", approved: "Approved", withdrawn: "Withdrawn", abandoned: "Abandoned",
};

/**
 * The status readers see: an approved workflow with a pending revision is Approved (its `status` is the revision's own
 * stage); the list shows, sorts and filters on this.
 *
 * @param workflow The workflow row.
 * @returns `approved` while a revision is pending, otherwise the stored status.
 */
export function servedStatus(workflow: Pick<Workflow, "status" | "has_pending_revision">): WorkflowStatus {
  return workflow.has_pending_revision ? "approved" : workflow.status;
}

/**
 * The badge beside Approved for a workflow being revised.
 *
 * @param workflow A workflow with a pending revision.
 * @returns The revision's stage, by name.
 */
export function revisionBadgeLabel(workflow: Pick<Workflow, "status">): string {
  return workflow.status === "under_review" ? "Revision under review" : "Draft revision";
}

export const WORKFLOW_STATUS_DESCRIPTION: Record<WorkflowStatus, string> = {
  draft: "Being written.",
  under_review: "Submitted and waiting for an approver.",
  approved: "Approved by an approver and in use. It is read-only until a revision is started.",
  withdrawn: "Taken out of use, with a reason. Kept for the record; it can be reinstated.",
  abandoned: "Dropped before it was approved, with a reason. It can be restarted.",
};

export type VersionEvent =
  | "saved" | "submitted" | "withdrawn" | "returned" | "approved" | "abandoned" | "left_use" | "reinstated" | "before_restore"
  | "discarded" | "imported" | "published" | "published_from_project" | "before_republish" | "copied";

export const VERSION_EVENT_LABEL: Record<VersionEvent, string> = {
  saved: "Saved", submitted: "Submitted for review", withdrawn: "Withdrawn", returned: "Returned to draft",
  approved: "Approved", abandoned: "Abandoned", left_use: "Withdrawn from use", reinstated: "Reinstated", before_restore: "Before a restore",
  discarded: "Discarded revision", imported: "Imported from a BPMN file",
  published: "Published to organisation", published_from_project: "Published from a project",
  before_republish: "Before publishing again", copied: "Copied from a workflow",
};

/**
 * What a kept version says about itself: the event that made it, who approved it when it is an approval, and the date.
 *
 * @param version The kept version.
 * @returns One line for a list row.
 */
export function versionSummary(version: Pick<WorkflowVersion, "event" | "created_by" | "created_at">): string {
  const by = version.event === "approved" ? ` by ${version.created_by.label}` : "";
  return `${VERSION_EVENT_LABEL[version.event]}${by}, ${new Date(version.created_at).toLocaleDateString()}`;
}

/** Where a project's setting comes from. */
export type ApprovalSource = "project" | "parent_project" | "organization" | "default";

/** The pill beside a setting's heading: where the value in effect comes from. */
export const APPROVAL_SOURCE_PILL: Record<ApprovalSource, string> = {
  project: "Set on this project", parent_project: "Inherited from parent project", organization: "Inherited from organisation",
  default: "Module default",
};

export const WORKFLOW_STATUS_TONE: Record<WorkflowStatus, "info" | "accent" | "muted"> = {
  draft: "info", under_review: "info", approved: "accent", withdrawn: "muted", abandoned: "muted",
};

export const STEP_TYPE_LABEL: Record<StepType, string> = {
  task: "Task", user_task: "User task", service_task: "Service task", manual_task: "Manual task", send_task: "Send task",
  receive_task: "Receive task", script_task: "Script task", business_rule_task: "Business rule task",
  event: "Event",
  exclusive_gateway: "Exclusive gateway", parallel_gateway: "Parallel gateway", inclusive_gateway: "Inclusive gateway",
  event_based_gateway: "Event-based gateway", complex_gateway: "Complex gateway",
  transaction: "Transaction", adhoc_sub_process: "Ad-hoc sub-process",
  data_object: "Data object", annotation: "Annotation",
};

/** What a step is called where a reader looks for its kind: an event by how it is drawn (`Start event`), any other step by its type. */
export const stepKindLabel = (step: { step_type: StepType; event_look: EventLook | null }): string =>
  step.step_type === "event" && step.event_look ? EVENT_LOOK_LABEL[step.event_look] : STEP_TYPE_LABEL[step.step_type];

export const LANE_KIND_LABEL: Record<LaneKind, string> = { pool: "Pool", lane: "Lane" };

export const FLOW_KIND_LABEL: Record<FlowKind, string> = {
  sequence: "Sequence", message: "Message", association: "Association", failure: "Failure",
};

/** Why a connection of each kind exists, as a step's connection list says it (a connection's own label replaces it). */
export const FLOW_REASON_LABEL: Record<FlowKind, string> = {
  sequence: "On completion", failure: "On failure", message: "On message", association: "Associated with",
};

/** What steps a workflow needs before it may be submitted or approved. */
export type ContentRule = "optional" | "steps_required";

export const CONTENT_RULE_LABEL: Record<ContentRule, string> = { optional: "Not required", steps_required: "Steps required" };

/** Whether a workflow needs a type: never, before it is submitted or approved, or from the moment it is created. */
export type TypeRule = "optional" | "required_to_approve" | "required_on_create";

export const TYPE_RULE_LABEL: Record<TypeRule, string> = {
  optional: "Optional", required_to_approve: "Required to submit or approve", required_on_create: "Required when created",
};

export type FlowSeverity = "error" | "warning";

/** One thing the flow check found. */
export interface FlowProblem {
  severity: FlowSeverity;
  code: string;
  message: string;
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

/** The workflow a step calls; `locked` means the viewer cannot open it, so nothing about it is given. */
export interface CallRef {
  locked: boolean;
  workflow_id: string | null;
  unique_code: string | null;
  title: string | null;
  project_id: string | null;
  organization_id: string | null;
  status: WorkflowStatus | null;
  from_project_code?: string | null;
}

/** A workflow a step may call. */
export interface CallTarget {
  workflow_id: string;
  unique_code: string;
  title: string;
  project_id: string | null;
  organization_id: string | null;
  status: WorkflowStatus;
  from_project_code?: string | null;
}

/** A step that calls a workflow. */
export interface Caller {
  workflow_id: string;
  unique_code: string;
  title: string;
  project_id: string | null;
  organization_id: string | null;
  step_id: string;
  step_code: string;
  step_name: string;
  target_workflow_id: string;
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
  call: CallRef;
  organization_copy: WorkflowRef | null;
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
  lanes: number;
  areas: number;
  stages: number;
  steps: number;
  flows: number;
  /** The names of the attached pictures that would be copied. */
  pictures: string[];
  calls: PublishCall[];
  /** The lanes whose actor belongs to the project, which the copy leaves out. */
  cleared_actors: { lane_name: string; actor: LaneActor }[];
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
  lane_label: LaneLabel;
  line_names: LineNames;
  connection_routing: ConnectionRouting;
  boundary_symbol: BoundarySymbol;
  boundary_position: BoundaryPosition;
  /** The views the page hides; their data is kept. */
  hidden_views: ViewKind[];
  /** The workflow's type: the entry of the type list a form selects, and its name; `null` when it has none. */
  workflow_type_id: string | null;
  workflow_type_name: string | null;
  /** What the type means; read on the workflow's own page, not in a list. */
  workflow_type_definition: string | null;
  status: WorkflowStatus;
  /** Withdrawn or abandoned: out of use and read-only. */
  is_ended: boolean;
  /** An approved version is still served while a draft revision of it is being written. */
  has_pending_revision: boolean;
  owner: Principal | null;
  step_count: number;
  /** How many kept versions the workflow has; the list loads them only when a row is opened. */
  version_count: number;
  row_version: number;
  created_at: string;
  updated_at: string;
}

/** A pool or a lane. A lane sits in a pool and, on a service blueprint, in an area. */
export interface Lane {
  id: string;
  name: string;
  kind: LaneKind;
  pool_id: string | null;
  area_id: string | null;
  position: number;
  /** The record the lane stands for. */
  actor: LaneActor | null;
}

/** A band of a service blueprint: its lanes, with an optional line drawn above it. */
export interface Area {
  id: string;
  name: string;
  position: number;
  line_above: boolean;
  line_label: string;
}

/** A named column of a service blueprint. */
export interface Stage {
  id: string;
  name: string;
  position: number;
}

/** An explicit connection between two steps. */
export interface Flow {
  id: string;
  source_step_id: string;
  target_step_id: string;
  flow_kind: FlowKind;
  label: string;
}

/** A connection the order of the steps implies: a sequence in one pool, a message across pools. */
export interface ImpliedFlow {
  source_step_id: string;
  target_step_id: string;
  flow_kind: FlowKind;
}

/**
 * A step with where it is set (`lane_id`, `stage_id`; null continues the previous step's) and where it sits once the
 * outline is read (`effective_*`).
 */
export interface Step extends ProjectScopedRow {
  id: string;
  project_id: string | null;
  organization_id: string | null;
  unique_code: string;
  name: string;
  description: string;
  step_type: StepType;
  /** What an event does to the flow where the order cannot say; `automatic` for a step that is not an event. */
  flow_role: FlowRole;
  /** What an event waits for; `none` for a step that is not an event. */
  trigger: EventTrigger;
  /** What the event waits for in words (the message, how long, the condition); empty with no trigger. */
  trigger_detail: string;
  /** How an event is drawn, derived on every read; null for a step that is not an event. */
  event_look: EventLook | null;
  parent_step_id: string | null;
  position: number;
  depth: number;
  has_children: boolean;
  /** The step's place in the outline (`2.1`), derived from the outline and never stored. */
  number: string;
  lane_id: string | null;
  stage_id: string | null;
  effective_pool_id: string | null;
  effective_lane_id: string | null;
  effective_area_id: string | null;
  effective_stage_id: string | null;
  pool_name: string | null;
  lane_name: string | null;
  area_name: string | null;
  stage_name: string | null;
  /** A saved BPMN position, in the coordinates of the step's pool; null leaves the position to the layout. */
  bpmn_x: number | null;
  bpmn_y: number | null;
  /** The workflow the step calls. */
  call: CallRef | null;
  workflow_id: string;
  workflow_code: string;
  workflow_title: string;
  row_version: number;
  created_at: string;
  updated_at: string;
}

/** What a workflow holds: one set of steps with the pools, lanes, areas, stages and connections around them. */
export interface WorkflowContent {
  workflow_id: string;
  lane_label: LaneLabel;
  line_names: LineNames;
  connection_routing: ConnectionRouting;
  boundary_symbol: BoundarySymbol;
  boundary_position: BoundaryPosition;
  hidden_views: ViewKind[];
  /** Where a person put the automatic start and end events and the error boundary events, by key (`drawingPlaces`). */
  drawing_places: Record<string, DrawingPlace>;
  lanes: Lane[];
  areas: Area[];
  stages: Stage[];
  /** In outline order, a parent before its children. */
  steps: Step[];
  flows: Flow[];
  implied_flows: ImpliedFlow[];
  /** The steps elsewhere that call this workflow. */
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

/** What reading a BPMN file would create and leave out. */
export interface BpmnImportPreview {
  title: string;
  pools: number;
  lanes: number;
  steps: number;
  connections: number;
  implied_connections: number;
  dropped: { kind: string; count: number }[];
  positions_discarded: boolean;
  warnings: string[];
}

/** The files the BPMN view downloads as from the server. */
export type BpmnFileFormat = "bpmn" | "svg";

/** The kinds of record a workflow can be marked as addressing. */
export type AddressedType = "pain_point" | "risk";

export const ADDRESSABLE_TYPES: readonly AddressedType[] = ["pain_point", "risk"];

/** Where a workflow already addresses a record: the workflow itself or one of its steps. */
export interface AddressedBy {
  kind: "workflow" | "step";
  id: string;
  unique_code: string;
  name: string | null;
}

/** A record linked to a workflow or to one of its steps. */
export interface RelatedRecord {
  /** Where the workflow the panel is for already has an Addresses link to this record. */
  addressed_by: AddressedBy[];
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
}

export interface RelatedType {
  type: string;
  label: string;
  count: number;
}

export interface RelatedRecords {
  /** The workflow whose links are listed; null when there is none to read, locked when the viewer may not open it. */
  source: WorkflowRef | null;
  types: RelatedType[];
  records: RelatedRecord[];
}

export interface WorkflowDetail extends Workflow {
  content: WorkflowContent;
  /** Whether the project uses the optional Under review step (always true for an organisation workflow). */
  review_step: boolean;
  /** The step types the type chooser lists first for this workflow; the rest are one level down. */
  common_step_types: StepType[];
  /** The states the viewer may move the workflow to. */
  allowed_next_statuses: WorkflowStatus[];
  /** Returning the workflow to draft needs a comment: someone else submitted it. */
  return_needs_comment: boolean;
  /** The pending revision of an Approved workflow and the version still in use; `null` when none is pending. */
  revision: { approved_version_no: number } | null;
  /** The kept version the content comes from (read-only); `null` when the content is the live content. */
  shown_version: WorkflowVersion | null;
  /** The review it is in is guarded, and (guarded reviews only) it changed since it was submitted. */
  review_guarded: boolean;
  changed_since_submission: boolean;
  /** For an organisation workflow, the project workflow it was published from. */
  published_from: WorkflowRef | null;
  /** For a project workflow, its organisation copies. */
  published_copies: WorkflowRef[];
  /** The workflows of the project this one replaces (*Supersedes*), and those that replace it. */
  replaces: WorkflowRef[];
  replaced_by: WorkflowRef[];
  /** Set only on the answer to an approval or to *Replaces*: what happened to each workflow the approved one replaces. */
  archive_outcomes: ArchiveOutcome[];
}

/** What happened to a workflow that an approved workflow replaces: archived, or left as it was with the reason. */
export interface ArchiveOutcome {
  workflow: WorkflowRef;
  archived: boolean;
  reason: string;
}

/** A new workflow made as a copy of another. */
export interface CopyValues {
  source_workflow_id: string;
  title?: string;
  source?: PublishSource;
  /** Also record that the copy replaces the source, so approving the copy archives the source. */
  replaces: boolean;
}

export interface WorkflowVersion {
  id: string;
  version_no: number;
  event: VersionEvent;
  comment: string;
  created_by: Principal;
  created_at: string;
  /** The version still served while a revision is pending. */
  is_served: boolean;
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
  content: WorkflowContent;
}

/** The settings of a workflow chosen from a list. */
export interface SettingChoices {
  lane_label: LaneLabel;
  line_names: LineNames;
  connection_routing: ConnectionRouting;
  boundary_symbol: BoundarySymbol;
  boundary_position: BoundaryPosition;
}

/** The default failure mode and the step that handles it. */
export interface FailureSettings {
  default_failure_description: string;
  default_failure_step_id: string | null;
}

/** The settings of a new workflow; the Advanced options section marks any value that differs. */
export const DEFAULT_SETTINGS: SettingChoices & FailureSettings = {
  lane_label: "name", line_names: "header", connection_routing: "merge",
  boundary_symbol: "cross", boundary_position: "on_edge",
  default_failure_description: "", default_failure_step_id: null,
};

/** Settings stored without the rest of the workflow's values; an omitted setting is unchanged. */
export type SettingChanges = Partial<SettingChoices & FailureSettings>;

export interface WorkflowValues {
  title: string;
  /** An entry of the scope's type list, or `null` for no type; absent leaves the saved type as it is. */
  workflow_type_id?: string | null;
  purpose: string;
  description: string;
  default_failure_description: string;
  default_failure_step_id: string | null;
  lane_label: LaneLabel;
  line_names: LineNames;
  connection_routing: ConnectionRouting;
  boundary_symbol: BoundarySymbol;
  boundary_position: BoundaryPosition;
  owner: PrincipalRef | null;
}

export interface StepValues {
  name: string;
  description: string;
  step_type: StepType;
  /** For an event only; absent leaves it as it is. */
  flow_role?: FlowRole;
  /** For an event only; absent leaves it as it is. */
  trigger?: EventTrigger;
  trigger_detail?: string;
  /** A pool or lane; null continues the previous step's. */
  lane_id: string | null;
  /** A stage; null continues the previous step's. */
  stage_id: string | null;
  /** The workflow the step calls; absent leaves it as it is, null removes it. */
  called_workflow_id?: string | null;
}

/** Where a new step goes: under a parent, at a place among its siblings or after another step. */
export interface StepPlace {
  parent_step_id?: string | null;
  position?: number | null;
  after_step_id?: string | null;
}

export interface LaneValues {
  name: string;
  kind: LaneKind;
  pool_id?: string | null;
  area_id?: string | null;
}

export interface AreaValues {
  name: string;
  line_above: boolean;
  line_label: string;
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
  /** The viewer may publish a project workflow to the organisation. */
  publish_workflows: boolean;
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

export interface ProjectTypeSettings {
  type_rule: TypeRule;
  source: ApprovalSource;
  own_type_rule: TypeRule | null;
  organization_default: TypeRule;
  locked: boolean;
}

export interface OrgTypeSettings {
  type_rule: TypeRule;
  locked: boolean;
}

export interface ProjectStepTypeSettings {
  common_step_types: StepType[];
  source: ApprovalSource;
  own_common_step_types: StepType[] | null;
  organization_default: StepType[];
  locked: boolean;
}

export interface OrgStepTypeSettings {
  common_step_types: StepType[];
  locked: boolean;
}

/** An organisation's workflow type. */
export interface WorkflowTypeDefinition {
  id: string;
  organization_id: string;
  name: string;
  sort_order: number;
  is_active: boolean;
  /** What belongs under this type; `null` when none was written. */
  definition: string | null;
}

/** One workflow type a form offers: an entry of the scope's list, with the definition in effect. */
export interface WorkflowTypeOption {
  id: string;
  name: string;
  display_order: number;
  is_enabled: boolean;
  source: "org" | "project_override" | "project_local";
  definition: string | null;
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
