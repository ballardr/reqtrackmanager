/**
 * Module: modules/workflow_capture/workflowFixtures
 *
 * Example workflows and a fake API for this module's stories.
 */
import { fn } from "storybook/test";

import { buildGraph } from "../../testing/artefactLinksFixtures";
import type { WorkflowApi } from "./api";
import type { Diagram, Step, Workflow, WorkflowDetail, WorkflowVersion, WorkflowVersionDetail } from "./types";

export const PROJECT_ID = "project-1";
export const ORG_ID = "org-1";
export const WORKFLOW_ID = "workflow-1";

export function buildWorkflow(overrides: Partial<Workflow> = {}): Workflow {
  return {
    id: WORKFLOW_ID, project_id: PROJECT_ID, organization_id: null, unique_code: "WFL-001", title: "Inspect a wind turbine",
    purpose: "Record the condition of the blades.", description: "The **pilot** flies a fixed pattern.",
    perspective: "current", derived_from: null, status: "draft", has_pending_revision: false,
    owner: { type: "org_group", id: "group-1", label: "Field team", member_count: 3, exists: true },
    diagram_count: 1, step_count: 2, row_version: 1, created_at: "2026-11-01T09:00:00Z", updated_at: "2026-11-02T09:00:00Z",
    ...overrides,
  };
}

export function buildStep(overrides: Partial<Step> = {}): Step {
  return {
    id: "step-1", project_id: PROJECT_ID, organization_id: null, unique_code: "STP-001", name: "Plan the flight",
    description: "", step_type: "user_task", position: 0, lane_id: "lane-1", lane_name: "Pilot", diagram_id: "diagram-1",
    diagram_name: "Outline", workflow_id: WORKFLOW_ID, workflow_code: "WFL-001", workflow_title: "Inspect a wind turbine",
    row_version: 1, created_at: "2026-11-01T09:00:00Z", updated_at: "2026-11-01T09:00:00Z",
    ...overrides,
  };
}

export function buildDiagram(overrides: Partial<Diagram> = {}): Diagram {
  return {
    id: "diagram-1", workflow_id: WORKFLOW_ID, name: "Outline", kind: "written", position: 0, is_primary: true, row_version: 3,
    lanes: [{ id: "lane-1", name: "Pilot", kind: "lane", position: 0 }],
    steps: [
      buildStep(),
      buildStep({ id: "step-2", unique_code: "STP-002", name: "Fly the pattern", step_type: "manual_task", position: 1 }),
    ],
    flows: [{ id: "flow-1", source_step_id: "step-1", target_step_id: "step-2", flow_kind: "sequence", label: "Plan agreed" }],
    ...overrides,
  };
}

export function buildDetail(overrides: Partial<WorkflowDetail> = {}): WorkflowDetail {
  return {
    ...buildWorkflow(), diagrams: [buildDiagram()], approval_required: false, allowed_next_statuses: ["active", "archived"],
    return_needs_comment: false, revision: null, ...overrides,
  };
}

export function buildVersion(overrides: Partial<WorkflowVersion> = {}): WorkflowVersion {
  return {
    id: "version-1", version_no: 1, event: "activated", comment: "First agreed version",
    created_by: { type: "user", id: "user-1", label: "Avery Quinn", member_count: null, exists: true },
    created_at: "2026-11-02T09:00:00Z", is_active: false, ...overrides,
  };
}

export function buildVersionDetail(overrides: Partial<WorkflowVersionDetail> = {}): WorkflowVersionDetail {
  return {
    ...buildVersion(), title: "Inspect a wind turbine", purpose: "Record the condition of the blades.", description: "",
    perspective: "current", diagrams: [buildDiagram()], ...overrides,
  };
}

export const WORKFLOWS: Workflow[] = [
  buildWorkflow(),
  buildWorkflow({
    id: "workflow-2", unique_code: "WFL-002", title: "Inspect with automatic upload", perspective: "proposed",
    status: "active", owner: null, step_count: 5,
    derived_from: { id: WORKFLOW_ID, locked: false, unique_code: "WFL-001", title: "Inspect a wind turbine", project_id: PROJECT_ID, organization_id: null },
  }),
];

/** A fake of the module's API; each call is a spy. */
export function fakeWorkflowApi(overrides: Partial<WorkflowApi> = {}): WorkflowApi {
  return {
    list: fn(async () => WORKFLOWS),
    get: fn(async () => buildDetail()),
    step: fn(async () => buildStep({ id: "step-2" })),
    capabilities: fn(async () => ({ manage_workflows: true, approve_workflows: false, approval_required: false })),
    transition: fn(async () => buildDetail()),
    versions: fn(async () => []),
    version: fn(async () => buildVersionDetail()),
    saveVersion: fn(async () => buildVersionDetail()),
    restoreVersion: fn(async () => buildDetail()),
    discardRevision: fn(async () => buildDetail()),
    files: fn(async () => []),
    uploadFile: fn(async (_scope, _id, file: File) => ({
      id: "file-9", filename: file.name, content_type: file.type, size_bytes: file.size, uploaded_by: "user-1",
      created_at: "2026-11-02T09:00:00Z", confidential: false,
    }) as never),
    removeFile: fn(async () => undefined),
    ...overrides,
  };
}

/** What the shared cards of a project page read (links, comments), each empty. */
export function emptyGraph() {
  return buildGraph([]);
}
