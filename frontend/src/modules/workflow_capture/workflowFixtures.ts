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
  BLUEPRINT_AREA_LABEL, STEP_TYPE_LABEL, type Blueprint, type BlueprintArea, type BlueprintSave, type CallRef,
  type CallTarget, type AdoptPreview, type Diagram, type LaneActor, type RelatedRecord, type RelatedRecords, type Drawing, type FlowKind, type PublishPreview, type UsedBy, type Step, type StepType, type Workflow, type WorkflowDetail, type WorkflowVersion, type WorkflowVersionDetail,
} from "./types";

export const PROJECT_ID = "project-1";
export const ORG_ID = "org-1";
export const WORKFLOW_ID = "workflow-1";

export function buildWorkflow(overrides: Partial<Workflow> = {}): Workflow {
  return {
    id: WORKFLOW_ID, project_id: PROJECT_ID, organization_id: null, unique_code: "WFL-001", title: "Inspect a wind turbine",
    purpose: "Record the condition of the blades.", description: "The **pilot** flies a fixed pattern.",
    default_failure_description: "", default_failure_step_id: null,
    perspective: "current", adopted_at: null, lane_label: "name", derived_from: null, status: "draft",
    has_pending_revision: false,
    owner: { type: "org_group", id: "group-1", label: "Field team", member_count: 3, exists: true },
    diagram_count: 1, step_count: 2, row_version: 1, created_at: "2026-11-01T09:00:00Z", updated_at: "2026-11-02T09:00:00Z",
    ...overrides,
  };
}

/** A Persona of the project named as a lane's actor. */
export function buildActor(overrides: Partial<LaneActor> = {}): LaneActor {
  return {
    locked: false, type: "persona", id: "persona-1", type_label: "Persona", code: "PER-001", name: "Field pilot",
    organization_id: null, ...overrides,
  };
}

/** An actor the viewer cannot open. */
export const LOCKED_ACTOR: LaneActor = {
  locked: true, type: null, id: null, type_label: "", code: "", name: "", organization_id: null,
};

export const ACTOR_OPTIONS: LaneActor[] = [
  buildActor(),
  buildActor({ type: "stakeholder_group", id: "group-1", type_label: "Stakeholder group", code: "SGP-001", name: "Operations" }),
];

/** A call to another workflow of the same project. */
export function buildCall(overrides: Partial<CallRef> = {}): CallRef {
  return {
    locked: false, diagram_id: "diagram-called", diagram_name: "Pre-flight checks", workflow_id: "workflow-2",
    unique_code: "WFL-002", title: "Check the aircraft", project_id: PROJECT_ID, organization_id: null, status: "active",
    from_project_code: null, ...overrides,
  };
}

/** A call the viewer cannot open. */
export const LOCKED_CALL: CallRef = {
  locked: true, diagram_id: null, diagram_name: null, workflow_id: null, unique_code: null, title: null, project_id: null,
  organization_id: null, status: null,
};

export const CALL_TARGETS: CallTarget[] = [{
  workflow_id: "workflow-2", unique_code: "WFL-002", title: "Check the aircraft", project_id: PROJECT_ID,
  organization_id: null, status: "active",
  diagrams: [{ id: "diagram-called", name: "Pre-flight checks", kind: "written", is_primary: true }],
}];

/** One caller in a project and one the viewer cannot open. */
export const USED_BY: UsedBy = {
  callers: [{
    workflow_id: "workflow-2", unique_code: "WFL-002", title: "Check the aircraft", project_id: PROJECT_ID,
    organization_id: null, diagram_id: "diagram-called", step_id: "step-9", step_code: "STP-009",
    step_name: "Inspect before flight", target_diagram_id: "diagram-1",
  }],
  hidden: 1,
};

/** A first publish with one picture and one call the organisation has a copy of. */
export function buildPublishPreview(overrides: Partial<PublishPreview> = {}): PublishPreview {
  return {
    row_version: 1, source: "draft", sources: ["draft"], diagrams: 1, lanes: 1, stages: 0, steps: 2, flows: 1,
    pictures: ["site-plan.png"],
    cleared_actors: [],
    calls: [{
      step_id: "step-2", step_code: "STP-002", step_name: "Fly the pattern", diagram_name: "Outline", call: buildCall(),
      organization_copy: {
        id: "org-workflow-1", locked: false, unique_code: "WFL-100", title: "Check the aircraft", project_id: null,
        organization_id: ORG_ID,
      },
      organization_diagram_name: "Pre-flight checks",
    }],
    target: null, ...overrides,
  };
}

export function buildStep(overrides: Partial<Step> = {}): Step {
  return {
    id: "step-1", project_id: PROJECT_ID, organization_id: null, unique_code: "STP-001", name: "Plan the flight",
    description: "", step_type: "user_task", position: 0, lane_id: "lane-1", lane_name: "Pilot", stage_id: null, stage_name: null,
    diagram_id: "diagram-1",
    diagram_name: "Outline", workflow_id: WORKFLOW_ID, workflow_code: "WFL-001", workflow_title: "Inspect a wind turbine",
    diagram_element_id: null, call: null, row_version: 1, created_at: "2026-11-01T09:00:00Z",
    updated_at: "2026-11-01T09:00:00Z", ...overrides,
  };
}

export function buildDiagram(overrides: Partial<Diagram> = {}): Diagram {
  return {
    lane_label: "name",
    id: "diagram-1", workflow_id: WORKFLOW_ID, name: "Outline", kind: "written", position: 0, is_primary: true, row_version: 3,
    lanes: [{ id: "lane-1", name: "Pilot", kind: "lane", position: 0, diagram_element_id: null, area: null, actor: null }],
    stages: [],
    steps: [
      buildStep(),
      buildStep({ id: "step-2", unique_code: "STP-002", name: "Fly the pattern", step_type: "manual_task", position: 1 }),
    ],
    flows: [{
      id: "flow-1", source_step_id: "step-1", target_step_id: "step-2", flow_kind: "sequence", label: "Plan agreed",
      diagram_element_id: null,
    }],
    used_by: { callers: [], hidden: 0 },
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

/** A service blueprint of five lanes and three stages: four placed steps, one off the grid, two marked. */
export function buildBlueprint(overrides: Partial<Diagram> = {}): Blueprint {
  const areas = Object.entries(BLUEPRINT_AREA_LABEL) as [BlueprintArea, string][];
  const lanes = areas.map(([area, name], position) => ({
    id: `lane-${area}`, name, kind: "lane" as const, position, diagram_element_id: null, area, actor: null,
  }));
  const stages = ["Arrive", "Order", "Pay"].map((name, position) => ({ id: `stage-${position + 1}`, name, position }));
  const step = (number: number, name: string, area: BlueprintArea | null, stage: number | null) => buildStep({
    id: `step-${number}`, unique_code: `STP-00${number}`, name, step_type: "blueprint_step", position: number - 1,
    lane_id: area ? `lane-${area}` : null, lane_name: area ? BLUEPRINT_AREA_LABEL[area] : null,
    stage_id: stage ? `stage-${stage}` : null, stage_name: stage ? stages[stage - 1].name : null,
    diagram_id: "diagram-blueprint", diagram_name: "Visit",
  });
  return {
    diagram: buildDiagram({
      id: "diagram-blueprint", name: "Visit", kind: "service_blueprint", row_version: 3, lanes, stages,
      steps: [
        step(1, "Walk in", "customer_actions", 1), step(2, "Greet the customer", "frontstage_actions", 1),
        step(3, "Take the order", "frontstage_actions", 2), step(4, "Prepare the order", "backstage_actions", 2),
        step(5, "Print a receipt", null, null),
      ],
      flows: [
        { id: "flow-1", source_step_id: "step-1", target_step_id: "step-2", flow_kind: "sequence", label: "", diagram_element_id: null },
        { id: "flow-2", source_step_id: "step-3", target_step_id: "step-4", flow_kind: "message", label: "Order slip", diagram_element_id: null },
      ],
      ...overrides,
    }),
    markers: [
      { step_id: "step-3", pain_points: [{ id: "pain-1", unique_code: "PAI-001", project_id: PROJECT_ID, organization_id: null }], tags: [] },
      { step_id: "step-4", pain_points: [], tags: ["fail point"] },
    ],
    ids: {},
  };
}

/** What a save answers with: the content sent, with an id for each new `ref`. */
export function savedBlueprint(values: BlueprintSave, rowVersion: number): Blueprint {
  const ids: Record<string, string> = {};
  const real = (ref: string) => {
    if (!ref.startsWith("new:")) return ref;
    ids[ref] ??= `saved-${Object.keys(ids).length + 1}`;
    return ids[ref];
  };
  const base = buildBlueprint();
  const lanes = values.lanes.map((lane, position) => ({
    id: real(lane.ref), name: lane.name, area: lane.area, kind: "lane" as const, position, diagram_element_id: null, actor: null,
  }));
  const stages = values.stages.map((stage, position) => ({ id: real(stage.ref), name: stage.name, position }));
  const steps = values.steps.map((step, position) => buildStep({
    id: real(step.ref), unique_code: base.diagram.steps.find((s) => s.id === step.ref)?.unique_code ?? `STP-0${position + 10}`,
    name: step.name, description: step.description, step_type: "blueprint_step", position,
    lane_id: step.lane_ref && real(step.lane_ref), stage_id: step.stage_ref && real(step.stage_ref),
    diagram_id: "diagram-blueprint", diagram_name: "Visit",
  }));
  const flows = values.flows.map((flow) => ({
    id: real(flow.ref), source_step_id: real(flow.source_ref), target_step_id: real(flow.target_ref),
    flow_kind: flow.flow_kind, label: flow.label, diagram_element_id: null,
  }));
  return { diagram: { ...base.diagram, row_version: rowVersion, lanes, stages, steps, flows }, markers: base.markers, ids };
}

export function buildDetail(overrides: Partial<WorkflowDetail> = {}): WorkflowDetail {
  return {
    ...buildWorkflow(), diagrams: [buildDiagram()], approval_required: false, allowed_next_statuses: ["active", "archived"],
    return_needs_comment: false, revision: null, review_guarded: false, changed_since_submission: false,
    published_from: null, published_copies: [], proposals: [], can_adopt: false, ...overrides,
  };
}

export function buildVersion(overrides: Partial<WorkflowVersion> = {}): WorkflowVersion {
  return {
    id: "version-1", version_no: 1, event: "activated", comment: "First agreed version",
    created_by: { type: "user", id: "user-1", label: "Avery Quinn", member_count: null, exists: true },
    created_at: "2026-11-02T09:00:00Z", is_active: false, source: null, source_version_no: null, ...overrides,
  };
}

export function buildVersionDetail(overrides: Partial<WorkflowVersionDetail> = {}): WorkflowVersionDetail {
  return {
    ...buildVersion(), title: "Inspect a wind turbine", purpose: "Record the condition of the blades.", description: "",
    default_failure_description: "", default_failure_step_id: null, perspective: "current", diagrams: [buildDiagram()],
    ...overrides,
  };
}

/** A Pain Point linked to a step of the source workflow. */
export function buildRelatedRecord(overrides: Partial<RelatedRecord> = {}): RelatedRecord {
  return {
    type: "pain_point", type_label: "Pain Point", id: "pain-1", code: "PNP-001", title: "Blades are photographed twice",
    project_id: PROJECT_ID, organization_id: null, from_project_code: null, link_label: "Occurs at",
    on_step: { id: "step-1", unique_code: "STP-001", name: "Fly the pattern" }, addressed_by: [], ...overrides,
  };
}

/** The records linked to a workflow: two Pain Points, one already addressed by the proposal, and a Risk. */
export function buildRelatedRecords(overrides: Partial<RelatedRecords> = {}): RelatedRecords {
  const records = [
    buildRelatedRecord(),
    buildRelatedRecord({
      id: "pain-2", code: "PNP-002", title: "Reports are retyped", on_step: null, link_label: "Occurs at",
      addressed_by: [{ kind: "workflow", id: "workflow-9", unique_code: "WFL-009", name: null }],
    }),
    buildRelatedRecord({
      type: "risk", type_label: "Risk", id: "risk-1", code: "RSK-001", title: "A pilot misses a blade",
      link_label: "Is raised by",
    }),
  ];
  return {
    source: { id: WORKFLOW_ID, locked: false, unique_code: "WFL-001", title: "Inspect a wind turbine", project_id: PROJECT_ID, organization_id: null },
    types: [{ type: "pain_point", label: "Pain Points", count: 2 }, { type: "risk", label: "Risks", count: 1 }],
    records, ...overrides,
  };
}

/** What adopting a proposal derived from the project's current workflow would do. */
export function buildAdoptPreview(overrides: Partial<AdoptPreview> = {}): AdoptPreview {
  return {
    row_version: 3,
    previous: { id: WORKFLOW_ID, locked: false, unique_code: "WFL-001", title: "Inspect a wind turbine", project_id: PROJECT_ID, organization_id: null },
    previous_status: "active", can_archive_previous: true, archive_blocked_by: null, proposed_calls: [], ...overrides,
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
      publish_workflows: false,
    })),
    callTargets: fn(async () => CALL_TARGETS),
    publishPreview: fn(async () => buildPublishPreview()),
    publish: fn(async () => ({
      id: "org-workflow-2", locked: false, unique_code: "WFL-101", title: "Inspect a wind turbine", project_id: null,
      organization_id: ORG_ID,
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
    blueprint: fn(async () => buildBlueprint()),
    saveBlueprint: fn(async (_scope, _workflow, _diagram, values) => savedBlueprint(values, values.row_version + 1)),
    addStage: fn(async () => ({ id: "stage-9", name: "Leave", position: 3 })),
    updateStage: fn(async () => ({ id: "stage-1", name: "Arrive", position: 0 })),
    removeStage: fn(async () => undefined),
    actorOptions: fn(async () => ({ records: ACTOR_OPTIONS })),
    setLaneActor: fn(async (_scope, _workflow, _diagram, laneId, actor) => ({
      id: laneId, name: "Pilot", kind: "lane" as const, position: 0, diagram_element_id: null, area: null,
      actor: ACTOR_OPTIONS.find((o) => o.id === actor?.id) ?? null,
    })),
    addLane: fn(async () => ({ id: "lane-2", name: "Reviewer", kind: "lane" as const, position: 1, diagram_element_id: null, area: null, actor: null })),
    updateLane: fn(async () => ({ id: "lane-1", name: "Pilot", kind: "lane" as const, position: 0, diagram_element_id: null, area: null, actor: null })),
    removeLane: fn(async () => undefined),
    addStep: fn(async () => buildStep({ id: "step-3", unique_code: "STP-003" })),
    updateStep: fn(async () => buildStep()),
    removeStep: fn(async () => undefined),
    addFlow: fn(async () => buildDiagram().flows[0]),
    updateFlow: fn(async () => buildDiagram().flows[0]),
    removeFlow: fn(async () => undefined),
    derive: fn(async () => buildDetail({ id: "workflow-9", unique_code: "WFL-009", perspective: "proposed", title: "Inspect a wind turbine (proposed)" })),
    adoptPreview: fn(async () => buildAdoptPreview()),
    adopt: fn(async () => buildDetail({ id: "workflow-9", unique_code: "WFL-009", perspective: "current", status: "active" })),
    linkedRecords: fn(async () => buildRelatedRecords()),
    relatedRecords: fn(async () => buildRelatedRecords()),
    addresses: fn(async () => undefined),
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
    if (path.endsWith(`/orgs/${ORG_ID}`)) return { id: ORG_ID, name: "Field services", code: "FLD" };
    throw new Error(`Unmocked GET: ${path}`);
  });
}
