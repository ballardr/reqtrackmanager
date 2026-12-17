/**
 * Module: modules/workflow_capture/contentModel
 *
 * Every change a person can make to a workflow's content in the BPMN and Blueprint views, as plain functions: add, rename,
 * retype, place, move and remove steps; connect them; and change the pools, lanes, areas and stages around them.
 *
 * Responsibilities:
 * - Each function takes a `WorkflowContent` and returns a new one in which the outline has been read again (`resolveContent`),
 *   so the screen shows an unsaved change exactly as the server will once it has it.
 * - Say which connections the notation allows (`connectionProblem`).
 *
 * Design decisions:
 * - Pure functions of values, so undo and redo hold whole contents and a change is checked without a server.
 * - A record made here has an id that begins `new:` until the server has it (`isNew`); `contentSync` stores the
 *   difference between two contents.
 * - A saved BPMN position belongs to a step's pool: it is cleared when a change moves the step to another pool, as the
 *   server does.
 * - A step has children or a call, not both; a step with children cannot be given a call and the reverse (the server
 *   enforces the same rule).
 * - Deleting a lane, area, stage or step follows the server: steps set in a deleted lane or stage continue from the step
 *   before them, a deleted area leaves its lanes in none, and the children of a deleted step move up one level or go with it.
 *
 * Dependencies: `bpmnNotation`, `outline`.
 */
import { actorChoiceOf } from "./actorChoice";
import { linkProblem, type BpmnEndType } from "./bpmnNotation";
import { clearLevel } from "./drawingPlaces";
import { derivedType, resolveContent } from "./outline";
import type {
  Area, AreaValues, EventTrigger, Flow, FlowKind, FlowRole, Lane, LaneActor, LaneKind, Stage, Step, StepType, WorkflowContent,
} from "./types";

/** The names *Use the standard areas* gives, with the line above each (empty for none), top to bottom. */
export const STANDARD_AREAS: readonly [string, string][] = [
  ["Physical evidence", ""], ["Customer actions", ""], ["Frontstage actions", "Line of interaction"],
  ["Backstage actions", "Line of visibility"], ["Support processes", "Line of internal interaction"],
];

/** The most each part of a workflow holds, as the server limits them. */
export const LIMITS = { steps: 500, flows: 1000, lanes: 100, stages: 100, areas: 20, depth: 8 } as const;

const NEW = "new:";

/** A new record's id: unique in the browser and recognisable as not yet stored. */
export function newId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(8));
  return NEW + Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

/** Whether a record is made here and not stored yet. */
export const isNew = (id: string): boolean => id.startsWith(NEW);

/** A content as comparable text: what saving it would send. */
export function contentSignature(content: WorkflowContent): string {
  return JSON.stringify([
    content.lanes.map((l) => [l.id, l.name, l.kind, l.pool_id, l.area_id, l.position, actorChoiceOf(l.actor)]),
    content.areas.map((a) => [a.id, a.name, a.position, a.line_above, a.line_label]),
    content.stages.map((s) => [s.id, s.name, s.position]),
    content.steps.map((s) => [
      s.id, s.name, s.description, s.step_type, s.flow_role, s.trigger, s.trigger_detail, s.parent_step_id, s.position, s.lane_id, s.stage_id, s.bpmn_x, s.bpmn_y,
      s.call?.workflow_id ?? null,
    ]),
    content.flows.map((f) => [f.id, f.source_step_id, f.target_step_id, f.flow_kind, f.label]),
    Object.entries(content.drawing_places).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)),
  ]);
}

const byPosition = <T extends { position: number }>(items: readonly T[]): T[] => [...items].sort((a, b) => a.position - b.position);
const renumbered = <T extends { position: number }>(items: readonly T[]): T[] => items.map((item, position) => ({ ...item, position }));

/** The items renumbered with `id` at `position` among them (clamped), or `null` when there is no such item. */
function reposition<T extends { id: string; position: number }>(items: readonly T[], id: string, position: number): T[] | null {
  const ordered = byPosition(items);
  const moving = ordered.find((item) => item.id === id);
  if (!moving) return null;
  const others = ordered.filter((item) => item.id !== id);
  const at = Math.max(0, Math.min(position, others.length));
  return renumbered([...others.slice(0, at), moving, ...others.slice(at)]);
}

/** The steps of one parent in sibling order. */
export const siblingsOf = (content: WorkflowContent, parent: string | null): Step[] =>
  byPosition(content.steps.filter((s) => s.parent_step_id === parent));

/** The steps in outline order: each step followed by its children. */
export function outlineOrder(content: WorkflowContent): Step[] {
  const rows: Step[] = [];
  const walk = (parent: string | null) => {
    for (const step of siblingsOf(content, parent)) {
      rows.push(step);
      walk(step.id);
    }
  };
  walk(null);
  return rows;
}

/** A step as a person has not stored it yet. */
function blankStep(content: WorkflowContent, id: string, base: Partial<Step>): Step {
  return {
    id, project_id: null, organization_id: null, unique_code: "", name: "", description: "", step_type: "task",
    flow_role: "automatic", trigger: "none", trigger_detail: "", event_look: null, parent_step_id: null, position: 0, depth: 0, has_children: false, number: "", lane_id: null, stage_id: null,
    effective_pool_id: null, effective_lane_id: null, effective_area_id: null, effective_stage_id: null,
    pool_name: null, lane_name: null, area_name: null, stage_name: null, bpmn_x: null, bpmn_y: null, call: null,
    workflow_id: content.workflow_id, workflow_code: "", workflow_title: "", row_version: 0, created_at: "", updated_at: "",
    from_project_code: null, from_project_id: null, ...base,
  } as Step;
}

/** Clears the saved position of every step whose pool is not the one it had, and reads the outline. */
function settle(before: WorkflowContent, after: WorkflowContent): WorkflowContent {
  const read = resolveContent(after);
  const pools = new Map(before.steps.map((s) => [s.id, s.effective_pool_id]));
  return {
    ...read,
    steps: read.steps.map((s) => (
      pools.has(s.id) && pools.get(s.id) !== s.effective_pool_id && (s.bpmn_x !== null || s.bpmn_y !== null)
        ? { ...s, bpmn_x: null, bpmn_y: null } : s
    )),
  };
}

export interface Added {
  content: WorkflowContent;
  id: string;
}

export interface NewStep {
  name: string;
  step_type: StepType;
  flow_role?: FlowRole;
  trigger?: EventTrigger;
  trigger_detail?: string;
  description?: string;
  lane_id?: string | null;
  stage_id?: string | null;
  parent_step_id?: string | null;
  /** Right after this step, under its parent. */
  after_step_id?: string | null;
  position?: number | null;
  x?: number | null;
  y?: number | null;
}

/** Adds a step: after `after_step_id`, else at `position`, else last among the children of `parent_step_id`. */
export function addStep(content: WorkflowContent, values: NewStep): Added {
  const after = values.after_step_id ? content.steps.find((s) => s.id === values.after_step_id) : undefined;
  const parent = after ? after.parent_step_id : values.parent_step_id ?? null;
  const siblings = siblingsOf(content, parent);
  const at = after ? siblings.findIndex((s) => s.id === after.id) + 1 : Math.min(values.position ?? siblings.length, siblings.length);
  const id = newId();
  const added = blankStep(content, id, {
    name: values.name, description: values.description ?? "", step_type: values.step_type,
    flow_role: values.step_type === "event" ? values.flow_role ?? "automatic" : "automatic",
    ...triggerOf(values.step_type, values.trigger, values.trigger_detail),
    lane_id: values.lane_id ?? null, stage_id: values.stage_id ?? null, parent_step_id: parent, position: at,
    bpmn_x: values.x ?? null, bpmn_y: values.y ?? null,
  });
  const group = renumbered([...siblings.slice(0, at), added, ...siblings.slice(at)]);
  const positions = new Map(group.map((s) => [s.id, s.position]));
  const steps = [...content.steps.map((s) => (positions.has(s.id) ? { ...s, position: positions.get(s.id) as number } : s)), group[at]];
  return { content: settle(content, { ...content, steps }), id };
}

/** The content with the saved positions of one level (its steps, its automatic events, its boundary events) cleared. */
export function arrangeLevel(content: WorkflowContent, level: string | null): WorkflowContent {
  const cleared = clearLevel(content, level);
  return { ...cleared, steps: cleared.steps.map((s) => (s.parent_step_id === level ? { ...s, bpmn_x: null, bpmn_y: null } : s)) };
}

/** The fields of a step a person changes in place. */
export type StepChanges = Partial<Pick<Step, "name" | "description" | "step_type" | "flow_role" | "trigger" | "trigger_detail" | "lane_id" | "stage_id" | "bpmn_x" | "bpmn_y" | "call">>;

/** The trigger fields a step of this type holds: an event keeps its trigger (words only with one), any other step has none. */
export function triggerOf(type: StepType, trigger: EventTrigger = "none", detail = ""): Pick<Step, "trigger" | "trigger_detail"> {
  return type === "event" && trigger !== "none" ? { trigger, trigger_detail: detail } : { trigger: "none", trigger_detail: "" };
}

export function updateStep(content: WorkflowContent, id: string, changes: StepChanges): WorkflowContent {
  const changed = (s: Step): Step => {
    const next = { ...s, ...changes };
    return { ...(next.step_type === "event" ? next : { ...next, flow_role: "automatic" as const }), ...triggerOf(next.step_type, next.trigger, next.trigger_detail) };
  };
  return settle(content, { ...content, steps: content.steps.map((s) => (s.id === id ? changed(s) : s)) });
}

/** Whether `ancestor` is `id` or one of its parents. */
function within(content: WorkflowContent, id: string, ancestor: string): boolean {
  const parents = new Map(content.steps.map((s) => [s.id, s.parent_step_id]));
  for (let current: string | null | undefined = id, guard = 0; current && guard < 1000; current = parents.get(current), guard += 1) {
    if (current === ancestor) return true;
  }
  return false;
}

/** Why a step cannot go there, or `null`. */
export function moveProblem(content: WorkflowContent, id: string, parent: string | null): string | null {
  if (parent === null) return null;
  if (within(content, parent, id)) return "A step cannot be moved under itself.";
  const target = content.steps.find((s) => s.id === parent);
  if (target?.call) return "A step that calls a workflow cannot have child steps.";
  if ((target?.depth ?? 0) + 1 >= LIMITS.depth) return `Steps are nested at most ${LIMITS.depth} levels deep.`;
  return null;
}

/** Moves a step under `parent` (the top level when `null`): at `position`, else right after `after`, else last. */
export function moveStep(
  content: WorkflowContent, id: string, place: { parent_step_id: string | null; position?: number | null; after_step_id?: string | null },
): WorkflowContent {
  const moving = content.steps.find((s) => s.id === id);
  if (!moving) return content;
  const after = place.after_step_id ? content.steps.find((s) => s.id === place.after_step_id) : undefined;
  const parent = after ? after.parent_step_id : place.parent_step_id;
  if (moveProblem(content, id, parent) !== null) return content;
  const was = siblingsOf(content, moving.parent_step_id);
  const others = siblingsOf(content, parent).filter((s) => s.id !== id);
  const at = after ? others.findIndex((s) => s.id === after.id) + 1 : Math.min(place.position ?? others.length, others.length);
  const target = renumbered([...others.slice(0, at), { ...moving, parent_step_id: parent }, ...others.slice(at)]);
  const old = renumbered(was.filter((s) => s.id !== id));
  const positions = new Map<string, Step>([...(parent === moving.parent_step_id ? [] : old), ...target].map((s) => [s.id, s]));
  return settle(content, { ...content, steps: content.steps.map((s) => positions.get(s.id) ?? s) });
}

/** Removes a step and the connections it has; its children move up one level or are removed with it. */
export function removeStep(content: WorkflowContent, id: string, children: "move_up" | "delete" = "move_up"): WorkflowContent {
  const gone = new Set([id]);
  if (children === "delete") {
    for (let grew = true; grew;) {
      grew = false;
      for (const s of content.steps) {
        if (s.parent_step_id !== null && gone.has(s.parent_step_id) && !gone.has(s.id)) {
          gone.add(s.id);
          grew = true;
        }
      }
    }
  }
  const removed = content.steps.find((s) => s.id === id);
  if (!removed) return content;
  const lifted = siblingsOf(content, id);
  const above = removed.parent_step_id;
  const group = siblingsOf(content, above).filter((s) => s.id !== id);
  const at = siblingsOf(content, above).findIndex((s) => s.id === id);
  const merged = children === "delete" ? group : [...group.slice(0, at), ...lifted.map((s) => ({ ...s, parent_step_id: above })), ...group.slice(at)];
  const placed = new Map(renumbered(merged).map((s) => [s.id, s]));
  const steps = content.steps.filter((s) => !gone.has(s.id)).map((s) => placed.get(s.id) ?? s);
  const flows = content.flows.filter((f) => !gone.has(f.source_step_id) && !gone.has(f.target_step_id));
  return settle(content, { ...content, steps, flows });
}

/** Why a connection is not allowed, or `null`. `kind` and the two steps are checked against the notation and the limits. */
export function connectionProblem(
  content: WorkflowContent, kind: FlowKind, sourceId: string, targetId: string, label = "",
): string | null {
  const source = content.steps.find((s) => s.id === sourceId);
  const target = content.steps.find((s) => s.id === targetId);
  if (!source || !target) return "Both ends of a connection are steps of this workflow.";
  if (content.flows.length >= LIMITS.flows) return `A workflow holds at most ${LIMITS.flows} connections.`;
  if (sourceId === targetId && kind !== "sequence") return "Only a sequence connection can return to its own step.";
  if (content.flows.some((f) => f.source_step_id === sourceId && f.target_step_id === targetId && f.flow_kind === kind)) {
    return "These steps are already connected that way.";
  }
  const type = (s: Step): BpmnEndType => derivedType(s.step_type, s.call !== null, s.has_children);
  return linkProblem(kind, type(source), type(target), label, source.effective_pool_id === target.effective_pool_id);
}

/** The kind a new connection between two steps takes: an association with a note or data object, a message across pools. */
export function kindBetween(content: WorkflowContent, sourceId: string, targetId: string): FlowKind {
  const source = content.steps.find((s) => s.id === sourceId);
  const target = content.steps.find((s) => s.id === targetId);
  if (!source || !target) return "sequence";
  if (["annotation", "data_object"].includes(source.step_type) || ["annotation", "data_object"].includes(target.step_type)) return "association";
  return source.effective_pool_id === target.effective_pool_id ? "sequence" : "message";
}

export function addFlow(content: WorkflowContent, values: { source: string; target: string; kind: FlowKind; label?: string }): Added {
  const id = newId();
  const flow: Flow = { id, source_step_id: values.source, target_step_id: values.target, flow_kind: values.kind, label: values.label ?? "" };
  return { content: settle(content, { ...content, flows: [...content.flows, flow] }), id };
}

export function updateFlow(content: WorkflowContent, id: string, changes: Partial<Pick<Flow, "flow_kind" | "label" | "source_step_id" | "target_step_id">>): WorkflowContent {
  return settle(content, { ...content, flows: content.flows.map((f) => (f.id === id ? { ...f, ...changes } : f)) });
}

export function removeFlow(content: WorkflowContent, id: string): WorkflowContent {
  return settle(content, { ...content, flows: content.flows.filter((f) => f.id !== id) });
}

/** The pool a lane or pool belongs to: a pool's own id, a lane's pool. */
export const poolOfLane = (lane: Lane): string | null => (lane.kind === "pool" ? lane.id : lane.pool_id);

const sameScope = (a: Lane, kind: LaneKind, poolId: string | null) => a.kind === kind && (kind === "pool" || a.pool_id === poolId);

/** Why a name is not allowed for a pool or lane, or `null`: names are unique among pools and among the lanes of one pool. */
export function laneNameProblem(content: WorkflowContent, name: string, kind: LaneKind, poolId: string | null, exceptId?: string): string | null {
  if (!name.trim()) return "A name is required.";
  const same = content.lanes.some((l) => l.id !== exceptId && sameScope(l, kind, poolId) && l.name.toLowerCase() === name.trim().toLowerCase());
  return same ? `A ${kind} named "${name.trim()}" already exists${kind === "lane" ? " in this pool" : ""}.` : null;
}

export function addLane(content: WorkflowContent, values: { name: string; kind: LaneKind; pool_id?: string | null; area_id?: string | null }): Added {
  const id = newId();
  const pool = values.kind === "lane" ? values.pool_id ?? null : null;
  const position = content.lanes.filter((l) => sameScope(l, values.kind, pool)).length;
  const lane: Lane = {
    id, name: values.name.trim(), kind: values.kind, pool_id: pool, area_id: values.kind === "lane" ? values.area_id ?? null : null,
    position, actor: null,
  };
  return { content: settle(content, { ...content, lanes: [...content.lanes, lane] }), id };
}

/** Names the record a pool or lane stands for; `null` removes it. */
export function setLaneActor(content: WorkflowContent, id: string, actor: LaneActor | null): WorkflowContent {
  return { ...content, lanes: content.lanes.map((l) => (l.id === id ? { ...l, actor } : l)) };
}

/**
 * Changes a pool's or lane's name, a lane's pool or a lane's area. A lane given another pool (or none) takes the last place
 * among that group's lanes, and the group it left is renumbered, so no two lanes of a group share a place.
 */
export function updateLane(
  content: WorkflowContent, id: string, changes: Partial<Pick<Lane, "name" | "pool_id" | "area_id">>,
): WorkflowContent {
  const lane = content.lanes.find((l) => l.id === id);
  const regrouped = lane !== undefined && changes.pool_id !== undefined && changes.pool_id !== lane.pool_id;
  let lanes = content.lanes.map((l) => (l.id === id ? { ...l, ...changes } : l));
  if (regrouped) {
    const place = content.lanes.filter((l) => l.id !== id && sameScope(l, "lane", changes.pool_id ?? null)).length;
    const left = renumbered(byPosition(lanes.filter((l) => l.id !== id && sameScope(l, "lane", lane.pool_id))));
    const renumberedLeft = new Map(left.map((l) => [l.id, l.position]));
    lanes = lanes.map((l) => (l.id === id ? { ...l, position: place } : renumberedLeft.has(l.id) ? { ...l, position: renumberedLeft.get(l.id) as number } : l));
  }
  return settle(content, { ...content, lanes });
}

/** Creates an area named `name` and gives it to the lane, as one change. */
export function addAreaToLane(content: WorkflowContent, laneId: string, name: string): WorkflowContent {
  const made = addArea(content, { name, line_above: false, line_label: "" });
  return updateLane(made.content, laneId, { area_id: made.id });
}

/** Puts the pool or lane at `position` among those of its own group (the pools, the lanes of one pool, or the lanes of no pool). */
export function moveLaneTo(content: WorkflowContent, id: string, position: number): WorkflowContent {
  const lane = content.lanes.find((l) => l.id === id);
  if (!lane) return content;
  const group = content.lanes.filter((l) => sameScope(l, lane.kind, lane.pool_id));
  const moved = reposition(group, id, position);
  if (!moved) return content;
  const positions = new Map(moved.map((l) => [l.id, l.position]));
  return settle(content, { ...content, lanes: content.lanes.map((l) => (positions.has(l.id) ? { ...l, position: positions.get(l.id) as number } : l)) });
}

/** Removes a lane, or a pool with its lanes; steps set in one continue from the step before them. */
export function removeLane(content: WorkflowContent, id: string): WorkflowContent {
  const lane = content.lanes.find((l) => l.id === id);
  if (!lane) return content;
  const gone = new Set([id, ...(lane.kind === "pool" ? content.lanes.filter((l) => l.pool_id === id).map((l) => l.id) : [])]);
  const kept = content.lanes.filter((l) => !gone.has(l.id));
  const lanes = kept.map((l) => {
    const scope = byPosition(kept.filter((o) => sameScope(o, l.kind, l.pool_id)));
    return { ...l, position: scope.findIndex((o) => o.id === l.id) };
  });
  const steps = content.steps.map((s) => (s.lane_id !== null && gone.has(s.lane_id) ? { ...s, lane_id: null } : s));
  return settle(content, { ...content, lanes, steps });
}

export function addArea(content: WorkflowContent, values: AreaValues): Added {
  const id = newId();
  const area: Area = { id, name: values.name.trim(), position: content.areas.length, line_above: values.line_above, line_label: values.line_label };
  return { content: settle(content, { ...content, areas: [...content.areas, area] }), id };
}

/** Creates the five standard areas after the existing ones, skipping a name the workflow has. */
export function addStandardAreas(content: WorkflowContent): WorkflowContent {
  let next = content;
  for (const [name, line] of STANDARD_AREAS) {
    if (next.areas.some((a) => a.name.toLowerCase() === name.toLowerCase()) || next.areas.length >= LIMITS.areas) continue;
    next = addArea(next, { name, line_above: line !== "", line_label: line }).content;
  }
  return next;
}

export function updateArea(content: WorkflowContent, id: string, changes: Partial<AreaValues>): WorkflowContent {
  return settle(content, { ...content, areas: content.areas.map((a) => (a.id === id ? { ...a, ...changes } : a)) });
}

export function removeArea(content: WorkflowContent, id: string): WorkflowContent {
  const areas = renumbered(byPosition(content.areas.filter((a) => a.id !== id)));
  const lanes = content.lanes.map((l) => (l.area_id === id ? { ...l, area_id: null } : l));
  return settle(content, { ...content, areas, lanes });
}

/** Puts the area at `position` among the areas, the others keeping their order. */
export function moveAreaTo(content: WorkflowContent, id: string, position: number): WorkflowContent {
  const areas = reposition(content.areas, id, position);
  return areas ? settle(content, { ...content, areas }) : content;
}

export function addStage(content: WorkflowContent, name: string): Added {
  const id = newId();
  const stage: Stage = { id, name: name.trim(), position: content.stages.length };
  return { content: settle(content, { ...content, stages: [...content.stages, stage] }), id };
}

export function updateStage(content: WorkflowContent, id: string, name: string): WorkflowContent {
  return settle(content, { ...content, stages: content.stages.map((s) => (s.id === id ? { ...s, name } : s)) });
}

export function removeStage(content: WorkflowContent, id: string): WorkflowContent {
  const stages = renumbered(byPosition(content.stages.filter((s) => s.id !== id)));
  const steps = content.steps.map((s) => (s.stage_id === id ? { ...s, stage_id: null } : s));
  return settle(content, { ...content, stages, steps });
}

/** Puts the stage at `position` among the stages, the others keeping their order. */
export function moveStageTo(content: WorkflowContent, id: string, position: number): WorkflowContent {
  const stages = reposition(content.stages, id, position);
  return stages ? settle(content, { ...content, stages }) : content;
}

/** A name a new record starts with that no other of its kind has: `Lane 2`, `Lane 3`. */
export function freeName(taken: readonly string[], base: string): string {
  const lower = new Set(taken.map((n) => n.toLowerCase()));
  for (let n = taken.length + 1; ; n += 1) {
    const candidate = `${base} ${n}`;
    if (!lower.has(candidate.toLowerCase())) return candidate;
  }
}
