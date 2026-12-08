/**
 * Module: modules/workflow_capture/workflowFixtures
 *
 * Example workflows and a fake API for this module's stories.
 */
import { fn, spyOn } from "storybook/test";

import { api } from "../../api/client";
import { buildGraph } from "../../testing/artefactLinksFixtures";
import type { WorkflowApi, WorkflowScope } from "./api";
import cases from "./bpmnCases.json";
import {
  STEP_TYPE_LABEL, type Diagram, type Drawing, type FlowKind, type Step, type StepType, type Workflow, type WorkflowDetail,
  type WorkflowVersion, type WorkflowVersionDetail,
} from "./types";

export const PROJECT_ID = "project-1";
export const ORG_ID = "org-1";
export const WORKFLOW_ID = "workflow-1";

export function buildWorkflow(overrides: Partial<Workflow> = {}): Workflow {
  return {
    id: WORKFLOW_ID, project_id: PROJECT_ID, organization_id: null, unique_code: "WFL-001", title: "Inspect a wind turbine",
    purpose: "Record the condition of the blades.", description: "The **pilot** flies a fixed pattern.",
    default_failure_description: "", default_failure_step_id: null,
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
    diagram_element_id: null, row_version: 1, created_at: "2026-11-01T09:00:00Z", updated_at: "2026-11-01T09:00:00Z",
    ...overrides,
  };
}

export function buildDiagram(overrides: Partial<Diagram> = {}): Diagram {
  return {
    id: "diagram-1", workflow_id: WORKFLOW_ID, name: "Outline", kind: "written", position: 0, is_primary: true, row_version: 3,
    lanes: [{ id: "lane-1", name: "Pilot", kind: "lane", position: 0, diagram_element_id: null }],
    steps: [
      buildStep(),
      buildStep({ id: "step-2", unique_code: "STP-002", name: "Fly the pattern", step_type: "manual_task", position: 1 }),
    ],
    flows: [{
      id: "flow-1", source_step_id: "step-1", target_step_id: "step-2", flow_kind: "sequence", label: "Plan agreed",
      diagram_element_id: null,
    }],
    ...overrides,
  };
}

/** A BPMN diagram with its document: the first of the shared cases, each element with its step. */
export function buildDrawing(overrides: Partial<Diagram> = {}): Drawing {
  const found = cases.documents[0];
  const steps = found.nodes.map((node, position) => buildStep({
    id: `step-${node.id}`, unique_code: `STP-00${position + 1}`, name: node.name || STEP_TYPE_LABEL[node.type as StepType],
    step_type: node.type as StepType, position, lane_id: null, lane_name: null, diagram_id: "diagram-bpmn",
    diagram_name: "Process", diagram_element_id: node.id,
  }));
  const stepOf = (element: string) => `step-${element}`;
  return {
    xml: found.xml,
    diagram: buildDiagram({
      id: "diagram-bpmn", name: "Process", kind: "bpmn", lanes: [], steps,
      flows: found.links.map((link) => ({
        id: `flow-${link.id}`, source_step_id: stepOf(link.source), target_step_id: stepOf(link.target),
        flow_kind: link.kind as FlowKind, label: link.label, diagram_element_id: link.id,
      })),
      ...overrides,
    }),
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
    default_failure_description: "", default_failure_step_id: null, perspective: "current", diagrams: [buildDiagram()],
    ...overrides,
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

/** The organisation's own list: it shares no record with a project's. */
export const SHARED_WORKFLOWS: Workflow[] = [
  buildWorkflow({
    id: "org-workflow-1", unique_code: "WFL-100", title: "Raise a purchase order", project_id: null,
    organization_id: ORG_ID,
  }),
];

/** A fake of the module's API; each call is a spy. */
export function fakeWorkflowApi(overrides: Partial<WorkflowApi> = {}): WorkflowApi {
  return {
    list: fn(async (scope: WorkflowScope) => (scope.kind === "org" ? SHARED_WORKFLOWS : WORKFLOWS)),
    get: fn(async () => buildDetail()),
    step: fn(async () => buildStep({ id: "step-2" })),
    capabilities: fn(async () => ({
      manage_workflows: true, manage_steps: true, approve_workflows: false, approval_required: false,
    })),
    create: fn(async () => buildDetail({ id: "workflow-9", unique_code: "WFL-009" })),
    update: fn(async () => buildDetail()),
    remove: fn(async () => undefined),
    addDiagram: fn(async () => buildDiagram({ id: "diagram-2", name: "Exceptions", steps: [], flows: [] })),
    updateDiagram: fn(async () => buildDiagram()),
    removeDiagram: fn(async () => undefined),
    drawing: fn(async () => buildDrawing()),
    saveDrawing: fn(async (_scope, _workflow, _diagram, values) => ({ ...buildDrawing({ row_version: 4 }), xml: values.xml })),
    importDiagram: fn(async () => ({ ...buildDrawing({ id: "diagram-3", name: "Imported" }), warnings: [] })),
    convertDiagram: fn(async () => buildDrawing({ id: "diagram-1", name: "Outline" })),
    diagramFile: fn(async () => new Blob(['<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>'], { type: "image/svg+xml" })),
    addLane: fn(async () => ({ id: "lane-2", name: "Reviewer", kind: "lane" as const, position: 1, diagram_element_id: null })),
    updateLane: fn(async () => ({ id: "lane-1", name: "Pilot", kind: "lane" as const, position: 0, diagram_element_id: null })),
    removeLane: fn(async () => undefined),
    addStep: fn(async () => buildStep({ id: "step-3", unique_code: "STP-003" })),
    updateStep: fn(async () => buildStep()),
    removeStep: fn(async () => undefined),
    addFlow: fn(async () => buildDiagram().flows[0]),
    updateFlow: fn(async () => buildDiagram().flows[0]),
    removeFlow: fn(async () => undefined),
    transition: fn(async () => buildDetail()),
    check: fn(async () => ({ error_count: 0, warning_count: 0, problems: [] })),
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

/** Answers what the shared cards, pickers and panels of this module's screens read from the live client. */
export function mockSharedReads() {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.includes("/link-graph")) return emptyGraph();
    if (path.includes("/comments/anchored")) return [];
    if (path.includes("/approval-separation/status/")) return { self_approved: false, needs_other_approver: false, restriction: null };
    if (path.includes("/comments")) return { comments: [], pins: [] };
    if (path.endsWith(`/projects/${PROJECT_ID}`)) return { id: PROJECT_ID, organization_id: ORG_ID };
    if (path.endsWith(`/orgs/${ORG_ID}/users`)) return [];
    throw new Error(`Unmocked GET: ${path}`);
  });
}
