/**
 * Module: modules/workflow_capture/types
 *
 * The shapes of the Workflow Capture API (`backend/app/modules/workflow_capture/schemas.py`) and the label maps of its
 * closed vocabularies (`enums.py`), which every place that shows one of these values reads.
 */
import type { ProjectScopedRow } from "../../api/projectScope";
import type { Principal } from "../../api/types";

export type WorkflowStatus = "draft" | "in_review" | "active" | "archived";
export type Perspective = "current" | "proposed";
export type DiagramKind = "written" | "bpmn" | "service_blueprint";
export type StepType =
  | "task" | "user_task" | "service_task" | "manual_task" | "send_task" | "receive_task"
  | "start_event" | "intermediate_event" | "end_event"
  | "exclusive_gateway" | "parallel_gateway" | "inclusive_gateway"
  | "call_activity" | "sub_process" | "data_object" | "annotation" | "blueprint_step";
export type LaneKind = "pool" | "lane";
export type FlowKind = "sequence" | "message" | "association" | "failure";

export const WORKFLOW_STATUS_LABEL: Record<WorkflowStatus, string> = {
  draft: "Draft", in_review: "In review", active: "Active", archived: "Archived",
};

export const WORKFLOW_STATUS_TONE: Record<WorkflowStatus, "info" | "accent" | "muted"> = {
  draft: "info", in_review: "info", active: "accent", archived: "muted",
};

export const PERSPECTIVE_LABEL: Record<Perspective, string> = { current: "Current", proposed: "Proposed" };

export const DIAGRAM_KIND_LABEL: Record<DiagramKind, string> = {
  written: "Written", bpmn: "BPMN", service_blueprint: "Service blueprint",
};

export const STEP_TYPE_LABEL: Record<StepType, string> = {
  task: "Task", user_task: "User task", service_task: "Service task", manual_task: "Manual task", send_task: "Send task",
  receive_task: "Receive task", start_event: "Start event", intermediate_event: "Intermediate event",
  end_event: "End event", exclusive_gateway: "Exclusive gateway", parallel_gateway: "Parallel gateway",
  inclusive_gateway: "Inclusive gateway", call_activity: "Call activity", sub_process: "Sub-process",
  data_object: "Data object", annotation: "Annotation", blueprint_step: "Blueprint step",
};

export const LANE_KIND_LABEL: Record<LaneKind, string> = { pool: "Pool", lane: "Lane" };

export const FLOW_KIND_LABEL: Record<FlowKind, string> = {
  sequence: "Sequence", message: "Message", association: "Association", failure: "Failure",
};

/** Another workflow a record names; `locked` means the viewer cannot open it, so only its id is given. */
export interface WorkflowRef {
  id: string;
  locked: boolean;
  unique_code: string | null;
  title: string | null;
  project_id: string | null;
  organization_id: string | null;
}

export interface Workflow extends ProjectScopedRow {
  id: string;
  project_id: string | null;
  organization_id: string | null;
  unique_code: string;
  title: string;
  purpose: string;
  description: string;
  perspective: Perspective;
  derived_from: WorkflowRef | null;
  status: WorkflowStatus;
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
}

export interface Flow {
  id: string;
  source_step_id: string;
  target_step_id: string;
  flow_kind: FlowKind;
  label: string;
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
  diagram_id: string;
  diagram_name: string;
  workflow_id: string;
  workflow_code: string;
  workflow_title: string;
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
  lanes: Lane[];
  steps: Step[];
  flows: Flow[];
}

export interface WorkflowDetail extends Workflow {
  diagrams: Diagram[];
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
