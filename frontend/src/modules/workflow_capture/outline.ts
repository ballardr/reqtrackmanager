/**
 * Module: modules/workflow_capture/outline
 *
 * What a workflow's one set of steps means once its outline is read: where each step sits, how the steps connect and
 * which steps are containers.
 *
 * Responsibilities:
 * - `resolve`: from steps, lanes and explicit connections, the order of the outline, each step's number, effective pool,
 *   lane, area and stage, and the connections the outline implies.
 * - `resolveContent`: the same, written into a `WorkflowContent` so a screen shows an unsaved edit as the server would.
 * - `derivedType`: the BPMN type a step is drawn as (an event as a start, intermediate or end event).
 *
 * Design decisions:
 * - A pure function of plain values with string ids: it is the browser's copy of
 *   `backend/app/modules/workflow_capture/outline.py`, and both pass the cases in `outlineCases.json`, so an edit that
 *   has not been saved re-flows exactly as it will once the server has it.
 * - A step's number is its place in the outline (`1`, `1.1`, `2`): its one-based index among its siblings after its
 *   parent's number, derived on every read and never stored. Every step counts, including one outside the flow.
 * - Effective values are never stored. A step's own place and stage win; otherwise the previous sibling's, otherwise
 *   the parent's. A child starts from its parent's value and the step after a group continues from the one before the
 *   group, so a child's lane never leaks out.
 * - An implied connection joins two consecutive siblings that take part in the flow unless the first is an event whose
 *   role ends the flow or has an explicit outgoing sequence connection, or the second is an event whose role starts the flow
 *   or the target of one. It is a sequence inside one pool and a message across pools.
 * - An event is one step type and `eventLooks` derives how it is drawn: nothing enters it (a sequence or failure
 *   connection, stored or implied) and its role starts the flow, or it is automatic and first in its process: a start;
 *   nothing leaves it and its role ends the flow, or it is automatic and last in its process: an end; otherwise
 *   intermediate. A connection always wins over a role, so none is refused because of one.
 *
 * Dependencies: this module's types.
 */
import type { EventLook, Flow, FlowKind, FlowRole, ImpliedFlow, Step, StepType, WorkflowContent } from "./types";

/** Step types that take no part in the flow. */
export const OUTSIDE_THE_FLOW: readonly StepType[] = ["annotation", "data_object"];
export const TASK_TYPES: readonly StepType[] = [
  "task", "user_task", "service_task", "manual_task", "send_task", "receive_task", "script_task", "business_rule_task",
];
const CONTAINER_VARIANTS: readonly StepType[] = ["transaction", "adhoc_sub_process"];

/** What a drawing shows beyond a step's own type: an event is drawn as one of three, and a call or children change a task. */
export type DrawnType =
  | Exclude<StepType, "event"> | "call_activity" | "sub_process" | "start_event" | "intermediate_event" | "end_event";

export interface StepIn {
  id: string;
  parent_id: string | null;
  position: number;
  step_type: StepType;
  place_id: string | null;
  stage_id: string | null;
  calls: boolean;
  /** Read for an event only. */
  flow_role: FlowRole;
}

export interface LaneIn {
  id: string;
  kind: "pool" | "lane";
  pool_id: string | null;
  area_id: string | null;
}

export interface FlowIn {
  source_id: string;
  target_id: string;
  kind: FlowKind;
}

export interface Effective {
  pool_id: string | null;
  lane_id: string | null;
  area_id: string | null;
  stage_id: string | null;
  depth: number;
}

export interface Resolved {
  order: string[];
  numbers: Map<string, string>;
  effective: Map<string, Effective>;
  implied: { source_id: string; target_id: string; kind: "sequence" | "message" }[];
  containers: Set<string>;
  /** How each event is drawn; a step that is not an event has none. */
  event_looks: Map<string, EventLook>;
}

/** Whether a step may have a failure path: a task, a transaction or ad-hoc sub-process, a call or a step with children. */
export function isActivity(stepType: StepType, calls = false, hasChildren = false): boolean {
  return TASK_TYPES.includes(stepType) || CONTAINER_VARIANTS.includes(stepType) || calls || hasChildren;
}

/**
 * The BPMN type a step is drawn as: a start, intermediate or end event for an event (intermediate when `eventLook` is not
 * given), a call activity for a step that calls, a sub-process for a task with children.
 */
export function derivedType(stepType: StepType, calls = false, hasChildren = false, eventLook: EventLook | null = null): DrawnType {
  if (stepType === "event") return `${eventLook ?? "intermediate"}_event`;
  if (calls) return "call_activity";
  if (hasChildren && TASK_TYPES.includes(stepType)) return "sub_process";
  return stepType;
}

type Inherited = [string | null, string | null, string | null];

/** Each step's parent with a missing parent, a step's own id and any cycle cut, so every step is reached from the top. */
function parentsOf(byId: Map<string, StepIn>): Map<string, string | null> {
  const parentOf = new Map<string, string | null>();
  for (const step of byId.values()) {
    parentOf.set(step.id, step.parent_id !== null && byId.has(step.parent_id) && step.parent_id !== step.id ? step.parent_id : null);
  }
  for (const start of [...byId.keys()].sort()) {
    const seen = new Set<string>();
    let current: string | null = start;
    while (current !== null && parentOf.get(current) !== null) {
      if (seen.has(current)) {
        parentOf.set(current, null);
        break;
      }
      seen.add(current);
      current = parentOf.get(current) ?? null;
    }
  }
  return parentOf;
}

const compare = (a: string, b: string) => (a < b ? -1 : a > b ? 1 : 0);

/** Reads the outline. A step whose parent is missing is a top-level step, and a cycle of parents is cut where it closes. */
export function resolve(steps: readonly StepIn[], lanes: readonly LaneIn[], flows: readonly FlowIn[]): Resolved {
  const laneById = new Map(lanes.map((lane) => [lane.id, lane]));
  const byId = new Map(steps.map((step) => [step.id, step]));
  const parentOf = parentsOf(byId);
  const children = new Map<string | null, StepIn[]>();
  for (const step of byId.values()) {
    const parent = parentOf.get(step.id) ?? null;
    children.set(parent, [...(children.get(parent) ?? []), step]);
  }
  for (const group of children.values()) group.sort((a, b) => a.position - b.position || compare(a.id, b.id));

  const result: Resolved = {
    order: [], numbers: new Map(), effective: new Map(), implied: [],
    containers: new Set([...children.keys()].filter((key): key is string => key !== null)),
    event_looks: new Map(),
  };
  const explicit = flows.filter((flow) => flow.kind === "sequence");
  const leaves = new Set(explicit.map((flow) => flow.source_id));
  const entered = new Set(explicit.map((flow) => flow.target_id));
  const isEvent = (step: StepIn): boolean => step.step_type === "event";

  const place = (placeId: string | null): [string | null, string | null] => {
    const lane = placeId ? laneById.get(placeId) : undefined;
    if (!lane) return [null, null];
    return lane.kind === "pool" ? [lane.id, null] : [lane.pool_id, lane.id];
  };

  const processes: StepIn[][] = [];
  const walk = (parent: string | null, inherited: Inherited, depth: number, prefix: string) => {
    let previous = inherited;
    const taking: StepIn[] = [];
    for (const [index, step] of (children.get(parent) ?? []).entries()) {
      const number = `${prefix}${index + 1}`;
      result.numbers.set(step.id, number);
      const [pool, lane] = step.place_id ? place(step.place_id) : [previous[0], previous[1]];
      const stage = step.stage_id !== null ? step.stage_id : previous[2];
      const area = lane !== null && laneById.has(lane) ? laneById.get(lane)?.area_id ?? null : null;
      result.effective.set(step.id, { pool_id: pool, lane_id: lane, area_id: area, stage_id: stage, depth });
      previous = [pool, lane, stage];
      result.order.push(step.id);
      if (!OUTSIDE_THE_FLOW.includes(step.step_type)) taking.push(step);
      if (children.has(step.id)) walk(step.id, previous, depth + 1, `${number}.`);
    }
    processes.push(...groupByPool(taking, result.effective));
    for (let i = 0; i + 1 < taking.length; i += 1) {
      const first = taking[i];
      const second = taking[i + 1];
      if (
        (isEvent(first) && first.flow_role === "end") || (isEvent(second) && second.flow_role === "start")
        || leaves.has(first.id) || entered.has(second.id)
      ) continue;
      const same = result.effective.get(first.id)?.pool_id === result.effective.get(second.id)?.pool_id;
      result.implied.push({ source_id: first.id, target_id: second.id, kind: same ? "sequence" : "message" });
    }
  };
  walk(null, [null, null, null], 0, "");
  result.event_looks = eventLooks(steps, flows, result, processes);
  return result;
}

/** The steps of one parent that take part in the flow, grouped by effective pool, each group in outline order. */
function groupByPool(taking: readonly StepIn[], effective: Map<string, Effective>): StepIn[][] {
  const groups = new Map<string | null, StepIn[]>();
  for (const step of taking) {
    const pool = effective.get(step.id)?.pool_id ?? null;
    groups.set(pool, [...(groups.get(pool) ?? []), step]);
  }
  return [...groups.values()];
}

/** How each event is drawn (see the design decisions). Message connections take no part. */
function eventLooks(
  steps: readonly StepIn[], flows: readonly FlowIn[], read: Resolved, processes: readonly (readonly StepIn[])[],
): Map<string, EventLook> {
  const looks = new Map<string, EventLook>();
  const events = new Map(steps.filter((s) => s.step_type === "event").map((s) => [s.id, s]));
  if (events.size === 0) return looks;
  const following = (kind: string) => kind === "sequence" || kind === "failure";
  const entering = new Set([
    ...flows.filter((f) => following(f.kind)).map((f) => f.target_id),
    ...read.implied.filter((i) => i.kind === "sequence").map((i) => i.target_id),
  ]);
  const leaving = new Set([
    ...flows.filter((f) => following(f.kind)).map((f) => f.source_id),
    ...read.implied.filter((i) => i.kind === "sequence").map((i) => i.source_id),
  ]);
  const first = new Set(processes.map((p) => p[0].id));
  const last = new Set(processes.map((p) => p[p.length - 1].id));
  for (const id of read.order) {
    const event = events.get(id);
    if (!event) continue;
    const automatic = event.flow_role === "automatic";
    if (!entering.has(id) && (event.flow_role === "start" || (automatic && first.has(id)))) looks.set(id, "start");
    else if (!leaving.has(id) && (event.flow_role === "end" || (automatic && last.has(id)))) looks.set(id, "end");
    else looks.set(id, "intermediate");
  }
  return looks;
}

/**
 * Writes the resolution into a content: the steps in outline order with their numbers, effective places, names, depth and
 * children, and the implied connections. Stored values (`lane_id`, `stage_id`, `position`) are not changed.
 */
export function resolveContent(content: WorkflowContent): WorkflowContent {
  const stepIn: StepIn[] = content.steps.map((s) => ({
    id: s.id, parent_id: s.parent_step_id, position: s.position, step_type: s.step_type, place_id: s.lane_id,
    stage_id: s.stage_id, calls: s.call !== null, flow_role: s.flow_role,
  }));
  const laneIn: LaneIn[] = content.lanes.map((l) => ({ id: l.id, kind: l.kind, pool_id: l.pool_id, area_id: l.area_id }));
  const flowIn: FlowIn[] = content.flows.map((f) => ({ source_id: f.source_step_id, target_id: f.target_step_id, kind: f.flow_kind }));
  const read = resolve(stepIn, laneIn, flowIn);
  const byId = new Map(content.steps.map((s) => [s.id, s]));
  const lanes = new Map(content.lanes.map((l) => [l.id, l]));
  const areas = new Map(content.areas.map((a) => [a.id, a]));
  const stages = new Map(content.stages.map((s) => [s.id, s]));
  const steps: Step[] = read.order.map((id) => {
    const step = byId.get(id) as Step;
    const e = read.effective.get(id) as Effective;
    return {
      ...step,
      depth: e.depth, has_children: read.containers.has(id), number: read.numbers.get(id) ?? "",
      event_look: read.event_looks.get(id) ?? null,
      effective_pool_id: e.pool_id, effective_lane_id: e.lane_id, effective_area_id: e.area_id, effective_stage_id: e.stage_id,
      pool_name: e.pool_id ? lanes.get(e.pool_id)?.name ?? null : null,
      lane_name: e.lane_id ? lanes.get(e.lane_id)?.name ?? null : null,
      area_name: e.area_id ? areas.get(e.area_id)?.name ?? null : null,
      stage_name: e.stage_id ? stages.get(e.stage_id)?.name ?? null : null,
    };
  });
  const implied: ImpliedFlow[] = read.implied.map((i) => ({
    source_step_id: i.source_id, target_step_id: i.target_id, flow_kind: i.kind,
  }));
  return { ...content, steps, implied_flows: implied };
}

/** A step's explicit connections that leave it, for an editor that offers to make an implied one explicit. */
export const leavingFlows = (flows: readonly Flow[], stepId: string): Flow[] =>
  flows.filter((f) => f.source_step_id === stepId);
