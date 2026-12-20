/**
 * Module: modules/workflow_capture/workflowFixtures
 *
 * Example workflows and a fake API for this module's stories.
 */
import { fn, spyOn } from "storybook/test";

import { api } from "../../api/client";
import { buildGraph } from "../../testing/artefactLinksFixtures";
import type { WorkflowApi, WorkflowScope } from "./api";
import { STANDARD_AREAS } from "./contentModel";
import { resolveContent } from "./outline";
import {
  type Area, type CallRef, type CallTarget, type Flow, type Lane, type LaneActor, type Marker,
  type PublishPreview, type TypeRule, type RelatedRecord, type RelatedRecords, type Stage, type Step, type UsedBy, type Workflow,
  type WorkflowContent, type WorkflowDetail, type WorkflowRef, type WorkflowTypeOption, type WorkflowVersion, type WorkflowVersionDetail,
} from "./types";

export const PROJECT_ID = "project-1";
export const ORG_ID = "org-1";
export const WORKFLOW_ID = "workflow-1";

export function buildWorkflow(overrides: Partial<Workflow> = {}): Workflow {
  return {
    id: WORKFLOW_ID, project_id: PROJECT_ID, organization_id: null, unique_code: "WFL-001", title: "Inspect a wind turbine",
    purpose: "Record the condition of the blades.", description: "The **pilot** flies a fixed pattern.",
    default_failure_description: "", default_failure_step_id: null,
    lane_label: "name", line_names: "header", connection_routing: "merge", boundary_symbol: "cross", boundary_position: "on_edge", status: "draft",
    has_pending_revision: false, is_archived: false,
    workflow_type_id: "type-data-flow", workflow_type_name: "Data flow",
    workflow_type_definition: "How data moves between systems, stores and processes, from input to output.",
    owner: { type: "org_group", id: "group-1", label: "Field team", member_count: 3, exists: true },
    hidden_views: [], step_count: 2, version_count: 0, row_version: 1, created_at: "2026-11-01T09:00:00Z", updated_at: "2026-11-02T09:00:00Z",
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
    locked: false, workflow_id: "workflow-2", unique_code: "WFL-002", title: "Check the aircraft",
    project_id: PROJECT_ID, organization_id: null, status: "approved", from_project_code: null, ...overrides,
  };
}

/** A call the viewer cannot open. */
export const LOCKED_CALL: CallRef = {
  locked: true, workflow_id: null, unique_code: null, title: null, project_id: null, organization_id: null, status: null,
};

export const CALL_TARGETS: CallTarget[] = [{
  workflow_id: "workflow-2", unique_code: "WFL-002", title: "Check the aircraft", project_id: PROJECT_ID,
  organization_id: null, status: "approved",
}];

/** One caller in a project and one the viewer cannot open. */
export const USED_BY: UsedBy = {
  callers: [{
    workflow_id: "workflow-2", unique_code: "WFL-002", title: "Check the aircraft", project_id: PROJECT_ID,
    organization_id: null, step_id: "step-9", step_code: "STP-009", step_name: "Inspect before flight",
    target_workflow_id: WORKFLOW_ID,
  }],
  hidden: 1,
};

/** A first publish with one picture and one call the organisation has a copy of. */
export function buildPublishPreview(overrides: Partial<PublishPreview> = {}): PublishPreview {
  return {
    row_version: 1, source: "draft", sources: ["draft"], lanes: 1, areas: 0, stages: 0, steps: 2, flows: 1,
    pictures: ["site-plan.png"],
    cleared_actors: [],
    calls: [{
      step_id: "step-2", step_code: "STP-002", step_name: "Fly the pattern", call: buildCall(),
      organization_copy: {
        id: "org-workflow-1", locked: false, unique_code: "WFL-100", title: "Check the aircraft", project_id: null,
        organization_id: ORG_ID,
      },
    }],
    target: null, ...overrides,
  };
}

/** A step as stored; its effective place is filled in by `buildContent`. */
export function buildStep(overrides: Partial<Step> = {}): Step {
  const lane = overrides.lane_id === undefined ? "lane-1" : overrides.lane_id;
  return {
    id: "step-1", project_id: PROJECT_ID, organization_id: null, unique_code: "STP-001", name: "Plan the flight",
    description: "", step_type: "user_task", flow_role: "automatic", trigger: "none", trigger_detail: "", event_look: null, parent_step_id: null, position: 0, depth: 0, has_children: false, number: "1",
    lane_id: lane, stage_id: null, effective_pool_id: null, effective_lane_id: lane, effective_area_id: null,
    effective_stage_id: null, pool_name: null, lane_name: lane ? "Pilot" : null, area_name: null, stage_name: null,
    bpmn_x: null, bpmn_y: null, call: null, workflow_id: WORKFLOW_ID, workflow_code: "WFL-001",
    workflow_title: "Inspect a wind turbine", row_version: 1, created_at: "2026-11-01T09:00:00Z",
    updated_at: "2026-11-01T09:00:00Z", ...overrides,
  };
}

export function buildLane(overrides: Partial<Lane> = {}): Lane {
  return { id: "lane-1", name: "Pilot", kind: "lane", pool_id: null, area_id: null, position: 0, actor: null, ...overrides };
}

/** A workflow's content, resolved as the server returns it. */
export function buildContent(overrides: Partial<WorkflowContent> = {}): WorkflowContent {
  return resolveContent({
    workflow_id: WORKFLOW_ID, lane_label: "name", line_names: "header", connection_routing: "merge", boundary_symbol: "cross", boundary_position: "on_edge", hidden_views: [], drawing_places: {},
    lanes: [buildLane()], areas: [], stages: [],
    steps: [
      buildStep(),
      buildStep({ id: "step-2", unique_code: "STP-002", name: "Fly the pattern", step_type: "manual_task", position: 1, lane_id: null }),
    ],
    flows: [{ id: "flow-1", source_step_id: "step-1", target_step_id: "step-2", flow_kind: "sequence", label: "Plan agreed" }],
    implied_flows: [], used_by: { callers: [], hidden: 0 },
    ...overrides,
  });
}

/**
 * A content with a pool of two lanes and a sub-process: Intake (start, check, a sub-process of two steps), a second
 * pool with one step and a message between them.
 */
export function buildBpmnContent(overrides: Partial<WorkflowContent> = {}): WorkflowContent {
  const lanes: Lane[] = [
    buildLane({ id: "pool-1", name: "Clinic", kind: "pool", position: 0 }),
    buildLane({ id: "lane-1", name: "Nurse", pool_id: "pool-1", position: 1 }),
    buildLane({ id: "lane-2", name: "Doctor", pool_id: "pool-1", position: 2 }),
    buildLane({ id: "pool-2", name: "Laboratory", kind: "pool", position: 3 }),
  ];
  const step = (n: number, name: string, extra: Partial<Step>) => buildStep({
    id: `step-${n}`, unique_code: `STP-00${n}`, name, position: n - 1, lane_id: null, ...extra,
  });
  const steps = [
    step(1, "Patient arrives", { step_type: "event", lane_id: "lane-1" }),
    step(2, "Check the record", { step_type: "user_task", position: 1 }),
    step(3, "Examine the patient", { step_type: "manual_task", position: 2, lane_id: "lane-2" }),
    step(4, "Take a sample", { step_type: "manual_task", parent_step_id: "step-3", position: 0 }),
    step(5, "Label the sample", { step_type: "manual_task", parent_step_id: "step-3", position: 1 }),
    step(6, "Analyse the sample", { step_type: "service_task", position: 3, lane_id: "pool-2" }),
  ];
  const flows: Flow[] = [
    { id: "flow-1", source_step_id: "step-3", target_step_id: "step-6", flow_kind: "message", label: "Sample" },
  ];
  return buildContent({ lanes, steps, flows, ...overrides });
}

/** A service blueprint of five areas, three stages and four placed steps, preceded by one with no place (two are marked). */
export function buildBlueprintContent(overrides: Partial<WorkflowContent> = {}): WorkflowContent {
  const areas: Area[] = STANDARD_AREAS.map(([name, line], position) => ({
    id: `area-${position + 1}`, name, position, line_above: line !== "", line_label: line,
  }));
  const lanes: Lane[] = areas.map((area, position) => buildLane({
    id: `lane-${position + 1}`, name: area.name, area_id: area.id, position,
  }));
  const stages: Stage[] = ["Arrive", "Order", "Pay"].map((name, position) => ({ id: `stage-${position + 1}`, name, position }));
  const step = (n: number, name: string, lane: number | null, stage: number | null, position = n) => buildStep({
    id: `step-${n}`, unique_code: `STP-00${n}`, name, step_type: "task", position,
    lane_id: lane ? `lane-${lane}` : null, stage_id: stage ? `stage-${stage}` : null,
  });
  return buildContent({
    lanes, areas, stages,
    steps: [
      step(5, "Print a receipt", null, null, 0), step(1, "Walk in", 2, 1), step(2, "Greet the customer", 3, 1),
      step(3, "Take the order", 3, 2), step(4, "Prepare the order", 4, 2),
    ],
    flows: [
      { id: "flow-1", source_step_id: "step-1", target_step_id: "step-2", flow_kind: "sequence", label: "" },
      { id: "flow-2", source_step_id: "step-3", target_step_id: "step-4", flow_kind: "message", label: "Order slip" },
    ],
    ...overrides,
  });
}

/**
 * A workflow with a pool of two lanes that have actors, the five standard areas (the lanes are in two of them) and four
 * stages, the shape of a real inspection workflow: the Configuration tab's lists at a realistic size.
 */
export function buildStructureContent(overrides: Partial<WorkflowContent> = {}): WorkflowContent {
  const areas: Area[] = STANDARD_AREAS.map(([name, line], position) => ({
    id: `area-${position + 1}`, name, position, line_above: line !== "", line_label: line,
  }));
  const lanes: Lane[] = [
    buildLane({ id: "pool-1", name: "Inspection team", kind: "pool", position: 0 }),
    buildLane({
      id: "lane-1", name: "Pilot", pool_id: "pool-1", area_id: "area-2", position: 1,
      actor: buildActor({ code: "SR-PER-001", name: "Field Inspector" }),
    }),
    buildLane({
      id: "lane-2", name: "Analyst", pool_id: "pool-1", area_id: "area-4", position: 2,
      actor: buildActor({ type: "stakeholder_group", id: "group-1", type_label: "Stakeholder group", code: "SR-SGP-001", name: "Client" }),
    }),
  ];
  const stages: Stage[] = ["Request", "Plan", "Fly", "Review"].map((name, position) => ({ id: `stage-${position + 1}`, name, position }));
  return buildContent({ lanes, areas, stages, steps: [], flows: [], ...overrides });
}

/**
 * A request-handling flow that shows every part of the branch graph: a gateway whose "Rejected" branch skips ahead, a
 * failure that returns to an earlier step, a connection that skips to the end and a step with two child steps. Rows in
 * outline order: 1 Receive request, 2 Check request, 3 Decide, 4 Approve, 5 Fulfil, 6 Reject, 7 Review (7.1 Collect
 * evidence, 7.2 Assess), 8 Done.
 */
export function buildFlowContent(overrides: Partial<WorkflowContent> = {}): WorkflowContent {
  const step = (n: number, name: string, step_type: Step["step_type"], extra: Partial<Step> = {}) => buildStep({
    id: `step-${n}`, unique_code: `STP-00${n}`, name, step_type, position: n - 1, lane_id: null, ...extra,
  });
  const flow = (id: string, source: number, target: number, flow_kind: Flow["flow_kind"], label: string): Flow => ({
    id, source_step_id: `step-${source}`, target_step_id: `step-${target}`, flow_kind, label,
  });
  return buildContent({
    lanes: [],
    steps: [
      step(1, "Receive request", "event", { position: 0 }),
      step(2, "Check request", "user_task", { position: 1 }),
      step(3, "Decide", "exclusive_gateway", { position: 2 }),
      step(4, "Approve", "user_task", { position: 3 }),
      step(5, "Fulfil", "service_task", { position: 4 }),
      step(6, "Reject", "user_task", { position: 5 }),
      step(7, "Review", "user_task", { position: 6 }),
      step(8, "Collect evidence", "manual_task", { parent_step_id: "step-7", position: 0 }),
      step(9, "Assess", "manual_task", { parent_step_id: "step-7", position: 1 }),
      step(10, "Done", "event", { position: 7 }),
    ],
    flows: [
      flow("flow-1", 3, 4, "sequence", "Approved"),
      flow("flow-2", 3, 6, "sequence", "Rejected"),
      flow("flow-3", 5, 10, "sequence", "Fulfilled"),
      flow("flow-4", 5, 2, "failure", "Check again"),
      flow("flow-5", 7, 10, "sequence", "Reviewed"),
    ],
    ...overrides,
  });
}

/** The markers of `buildBlueprintContent`: a Pain Point on one step and a tag on another. */
export const BLUEPRINT_MARKERS: Marker[] = [
  { step_id: "step-3", pain_points: [{ id: "pain-1", unique_code: "PAI-001", project_id: PROJECT_ID, organization_id: null }], tags: [] },
  { step_id: "step-4", pain_points: [], tags: ["fail point"] },
];

export function buildDetail(overrides: Partial<WorkflowDetail> = {}): WorkflowDetail {
  return {
    ...buildWorkflow(), content: buildContent(), allowed_next_statuses: ["under_review"], review_step: true,
    common_step_types: ["task", "user_task", "service_task", "event", "exclusive_gateway", "parallel_gateway"],
    return_needs_comment: false, revision: null, shown_version: null, review_guarded: false, changed_since_submission: false,
    published_from: null, published_copies: [], replaces: [], replaced_by: [], archive_outcomes: [], ...overrides,
  };
}

/** A reference to another workflow of the project, as the API names it. */
export function buildWorkflowRef(overrides: Partial<WorkflowRef> = {}): WorkflowRef {
  return {
    id: "workflow-2", locked: false, unique_code: "WFL-002", title: "Inspect with automatic upload", project_id: PROJECT_ID,
    organization_id: null, ...overrides,
  };
}

export function buildVersion(overrides: Partial<WorkflowVersion> = {}): WorkflowVersion {
  return {
    id: "version-1", version_no: 1, event: "approved", comment: "First agreed version",
    created_by: { type: "user", id: "user-1", label: "Avery Quinn", member_count: null, exists: true },
    created_at: "2026-11-02T09:00:00Z", is_served: false, source: null, source_version_no: null, ...overrides,
  };
}

export function buildVersionDetail(overrides: Partial<WorkflowVersionDetail> = {}): WorkflowVersionDetail {
  return {
    ...buildVersion(), title: "Inspect a wind turbine", purpose: "Record the condition of the blades.", description: "",
    default_failure_description: "", default_failure_step_id: null, content: buildContent(),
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

/** The records linked to a workflow: two Pain Points and a Risk. */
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
    source: buildWorkflowRef(),
    types: [{ type: "pain_point", label: "Pain Points", count: 2 }, { type: "risk", label: "Risks", count: 1 }],
    records, ...overrides,
  };
}

/** The types a project's form offers: two of the organisation's and one the project added. */
export const TYPE_OPTIONS: WorkflowTypeOption[] = [
  {
    id: "type-data-flow", name: "Data flow", display_order: 0, is_enabled: true, source: "org",
    definition: "How data moves between systems, stores and processes, from input to output.",
  },
  {
    id: "type-user-interaction", name: "User interaction", display_order: 1, is_enabled: true, source: "org",
    definition: "How a person and a system exchange steps, such as screens, requests and responses.",
  },
  {
    id: "type-field-operation", name: "Field operation", display_order: 2, is_enabled: true, source: "project_local",
    definition: null,
  },
];

export const WORKFLOWS: Workflow[] = [
  buildWorkflow(),
  buildWorkflow({
    id: "workflow-2", unique_code: "WFL-002", title: "Inspect with automatic upload",
    status: "approved", owner: null, step_count: 5, version_count: 2,
    workflow_type_id: "type-user-interaction", workflow_type_name: "User interaction", workflow_type_definition: null,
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
      manage_workflows: true, manage_steps: true, approve_workflows: false,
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
    updateSettings: fn(async () => buildDetail()),
    remove: fn(async () => undefined),
    setPlaces: fn(async (_scope, _workflow, places) => ({ places })),
    setViews: fn(async (_scope, _workflow, hidden) => buildDetail({ hidden_views: hidden })),
    markers: fn(async () => BLUEPRINT_MARKERS),
    viewFile: fn(async () => new Blob(['<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>'], { type: "image/svg+xml" })),
    previewBpmnImport: fn(async () => ({
      title: "Admit a patient", pools: 1, lanes: 2, steps: 6, connections: 5, implied_connections: 2,
      dropped: [{ kind: "data store", count: 1 }], positions_discarded: true, warnings: [],
    })),
    importBpmn: fn(async () => buildDetail({ id: "workflow-9", unique_code: "WFL-009", title: "Admit a patient" })),
    addLane: fn(async () => buildLane({ id: "lane-2", name: "Reviewer", position: 1 })),
    updateLane: fn(async () => buildLane()),
    removeLane: fn(async () => undefined),
    addArea: fn(async () => ({ id: "area-1", name: "Customer actions", position: 0, line_above: false, line_label: "" })),
    addStandardAreas: fn(async () => []),
    updateArea: fn(async () => ({ id: "area-1", name: "Customer actions", position: 0, line_above: false, line_label: "" })),
    removeArea: fn(async () => undefined),
    addStage: fn(async () => ({ id: "stage-9", name: "Leave", position: 3 })),
    updateStage: fn(async () => ({ id: "stage-1", name: "Arrive", position: 0 })),
    removeStage: fn(async () => undefined),
    actorOptions: fn(async () => ({ records: ACTOR_OPTIONS })),
    setLaneActor: fn(async (_scope, _workflow, laneId, actor) => buildLane({
      id: laneId, actor: ACTOR_OPTIONS.find((o) => o.id === actor?.id) ?? null,
    })),
    addStep: fn(async () => buildStep({ id: "step-3", unique_code: "STP-003" })),
    updateStep: fn(async () => buildStep()),
    moveStep: fn(async () => buildStep()),
    removeStep: fn(async () => undefined),
    addFlow: fn(async () => buildContent().flows[0]),
    updateFlow: fn(async () => buildContent().flows[0]),
    removeFlow: fn(async () => undefined),
    linkedRecords: fn(async () => buildRelatedRecords()),
    relatedRecords: fn(async () => buildRelatedRecords()),
    addresses: fn(async () => undefined),
    copy: fn(async () => buildDetail({ id: "workflow-9", unique_code: "WFL-009", title: "Inspect a wind turbine (copy)" })),
    supersede: fn(async () => buildDetail({ replaces: [buildWorkflowRef()] })),
    removeSupersession: fn(async () => buildDetail()),
    transition: fn(async () => buildDetail()),
    startRevision: fn(async () => buildDetail({ has_pending_revision: true })),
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
  installSharedReads("optional");
}

/** `mockSharedReads` for a scope whose type rule is `typeRule`, as a `beforeEach` of a story. */
export function mockSharedReadsWithTypeRule(typeRule: TypeRule) {
  return () => installSharedReads(typeRule);
}

function installSharedReads(typeRule: TypeRule) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.includes("/link-graph")) return emptyGraph();
    if (path.includes("/comments/anchored")) return [];
    if (path.includes("/approval-separation/status/")) return { self_approved: false, needs_other_approver: false, restriction: null };
    if (path.includes("/comments")) return { comments: [], pins: [] };
    if (path.endsWith("/workflow-types")) return TYPE_OPTIONS;
    if (path.endsWith("/type-settings")) return { type_rule: typeRule, source: "default", own_type_rule: null, organization_default: typeRule, locked: false };
    if (path.endsWith(`/projects/${PROJECT_ID}`)) return { id: PROJECT_ID, organization_id: ORG_ID };
    if (path.endsWith(`/orgs/${ORG_ID}/users`)) return [];
    if (path.endsWith(`/orgs/${ORG_ID}`)) return { id: ORG_ID, name: "Field services", code: "FLD" };
    throw new Error(`Unmocked GET: ${path}`);
  });
}
