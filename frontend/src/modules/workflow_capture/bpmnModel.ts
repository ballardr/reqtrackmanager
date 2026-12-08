/**
 * Module: modules/workflow_capture/bpmnModel
 *
 * What the BPMN editor edits: the elements of one diagram, their connections, its pools and lanes, as plain values, and
 * every change a person can make to the elements and connections. `bpmnPools` changes pools and lanes; `bpmnXml` reads a
 * document into this shape and writes it back.
 *
 * Responsibilities:
 * - Add, rename, retype, move and remove elements; connect them, change and re-route connections; put a step that is not
 *   on the drawing back on it.
 * - Say which connections BPMN notation allows (`linkProblem`) and which pool and lane a thing is in.
 * - Draw a failure path (`addFailurePath`) and list the connections as the diagram records them (`projectedLinks`).
 *
 * Design decisions:
 * - Pure functions returning new values, so undo and redo keep whole values.
 * - A connection holds every waypoint, both ends included. After a change of places (`settle`) a connection whose ends
 *   moved together moves with them, one with an end that moved or changed size alone is routed again, and any other keeps
 *   its path.
 * - A failure path is an error boundary event on an activity with a sequence flow leaving it, recorded as one `failure`
 *   connection from the activity. The event exists for its paths and goes with the last of them.
 * - An element's name may be empty: BPMN draws an unnamed event or gateway with no label, and its step then takes the
 *   type's name.
 * - `linkProblem` and `BPMN_SIZES` are the same rules as `backend/app/modules/workflow_capture/bpmn_xml.py`, and
 *   `bpmnCases.json` holds the cases both are tested against.
 *
 * Dependencies: `bpmnRouting` and this module's types.
 */
import { route, sideTowards, type Box, type Point } from "./bpmnRouting";
import { STEP_TYPE_LABEL, type FlowKind, type LaneKind, type Step, type StepType } from "./types";

export type { Box, Point };

/** The step types BPMN draws: every type but a service blueprint's cell. */
export type BpmnStepType = Exclude<StepType, "blueprint_step">;
export type BpmnEdgeKind = "sequence" | "message" | "association";
/** What a connection's end is: a step type, a pool, or an element that is not a step. */
export type BpmnEndType = StepType | "pool" | "other";

export interface BpmnNode extends Box {
  id: string;
  type: BpmnStepType;
  name: string;
  /** The pool or lane it is in. */
  container: string | null;
}

/** A pool or lane. */
export interface BpmnContainer extends Box {
  id: string;
  kind: LaneKind;
  name: string;
  /** The pool or lane a lane sits in. */
  parent: string | null;
  /** Its pool; a pool's own id. Null for a lane of a diagram without pools. */
  pool: string | null;
  /** Reads from left to right, with its name down the left side. */
  horizontal: boolean;
}

/** An element the product keeps and shows but does not record as a step: a boundary event, a data store, a group. */
export interface BpmnOther extends Box {
  id: string;
  /** The element's BPMN name, such as `boundaryEvent`. */
  tag: string;
  name: string;
  /** The activity a boundary event sits on. */
  attachedTo: string | null;
  /** Its pool. */
  container: string | null;
  /** An error boundary event on an activity, which draws failure paths. */
  error?: true;
}

export interface BpmnEdge {
  id: string;
  kind: BpmnEdgeKind;
  source: string;
  target: string;
  label: string;
  /** Every waypoint, from the source's side to the target's. */
  points: Point[];
}

export interface BpmnModel {
  nodes: BpmnNode[];
  edges: BpmnEdge[];
  /** Each pool followed by its lanes. */
  containers: BpmnContainer[];
  others: BpmnOther[];
  /** `{element id: step id}` of the steps put back on the drawing since it was last saved. */
  placed: Record<string, string>;
}

export const ACTIVITY_TYPES: readonly BpmnStepType[] = [
  "task", "user_task", "service_task", "manual_task", "script_task", "business_rule_task", "send_task", "receive_task",
  "call_activity", "sub_process", "transaction", "adhoc_sub_process",
];
export const EVENT_TYPES: readonly BpmnStepType[] = ["start_event", "intermediate_event", "end_event"];
export const GATEWAY_TYPES: readonly BpmnStepType[] = [
  "exclusive_gateway", "parallel_gateway", "inclusive_gateway", "event_based_gateway", "complex_gateway",
];
export const ARTEFACT_TYPES: readonly BpmnStepType[] = ["data_object", "annotation"];

/** The types in the order menus offer them, by group. */
export const BPMN_TYPE_GROUPS: readonly { group: string; types: readonly BpmnStepType[] }[] = [
  { group: "Activities", types: ACTIVITY_TYPES },
  { group: "Events", types: EVENT_TYPES },
  { group: "Gateways", types: GATEWAY_TYPES },
  { group: "Data and notes", types: ARTEFACT_TYPES },
];

export const BPMN_TYPES: readonly BpmnStepType[] = BPMN_TYPE_GROUPS.flatMap((g) => g.types);

const sizes = (types: readonly BpmnStepType[], width: number, height: number) =>
  Object.fromEntries(types.map((type) => [type, { width, height }]));

export const BOUNDARY_SIZE = { width: 36, height: 36 };

/** The size a new element of a type is drawn at. */
export const BPMN_SIZES = {
  ...sizes(ACTIVITY_TYPES, 120, 80),
  ...sizes(EVENT_TYPES, 36, 36),
  ...sizes(GATEWAY_TYPES, 50, 50),
  data_object: { width: 36, height: 50 },
  annotation: { width: 140, height: 50 },
} as Record<BpmnStepType, { width: number; height: number }>;

const ORIGIN = { x: 160, y: 120 };
const GAP = 60;
const ROW_WIDTH = 1400;
const ROW_BAND = 200;
/** The width of the band that holds a pool's name. */
export const POOL_BAND = 30;
/** The clear space kept inside a pool or lane around what is added to it. */
export const PADDING = 20;

/** The most elements, connections, and pools and lanes one diagram holds. */
export const MAX_NODES = 500;
export const MAX_EDGES = 1000;
export const MAX_CONTAINERS = 100;

export const EMPTY_MODEL: BpmnModel = { nodes: [], edges: [], containers: [], others: [], placed: {} };

/**
 * @param samePool Whether both ends are in one pool; true on a diagram without pools.
 * @returns Why BPMN notation does not allow this connection, or `null` when it does.
 */
export function linkProblem(
  kind: FlowKind, source: BpmnEndType, target: BpmnEndType, label = "", samePool = true,
): string | null {
  const ends = [source, target];
  const artefact = ends.includes("annotation") || ends.includes("data_object");
  const activity = ends.some((end) => ACTIVITY_TYPES.includes(end as BpmnStepType));
  if (kind === "sequence") {
    if (artefact) return "An annotation or data object is joined with an association, not a sequence connection.";
    if (ends.includes("pool") || !samePool) return "A sequence connection cannot leave its pool.";
    return null;
  }
  if (kind === "message") {
    if (samePool) return "A message connection joins two different pools.";
    if (artefact || ends.some((end) => GATEWAY_TYPES.includes(end as BpmnStepType))) {
      return "A message connection joins activities, events and pools.";
    }
    if (source === "start_event" || target === "end_event") {
      return "A start event sends no message and an end event receives none.";
    }
    return null;
  }
  if (kind === "failure") {
    if (!ACTIVITY_TYPES.includes(source as BpmnStepType)) return "A failure path starts at a task or sub-process.";
    if (["annotation", "data_object", "start_event"].includes(target)) {
      return "A failure path cannot lead to a start event, an annotation or a data object.";
    }
    if (ends.includes("pool") || !samePool) return "A failure path cannot leave its pool.";
    return null;
  }
  // What remains is an association.
  if (label) return "BPMN gives an association no label.";
  if (ends.includes("annotation")) return null;
  if (ends.includes("data_object") && activity) return null;
  return "An association joins an annotation to a step, or a data object to a task or sub-process.";
}

/** A new element id with a readable prefix. `getRandomValues` also works on a page served without TLS. */
export function newElementId(prefix: string): string {
  const bytes = crypto.getRandomValues(new Uint8Array(6));
  return `${prefix}_${Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("")}`;
}

/** The name a new element starts with: an activity or note is named for its type; an event or gateway starts unnamed. */
export function startingName(type: BpmnStepType): string {
  return ACTIVITY_TYPES.includes(type) || ARTEFACT_TYPES.includes(type) ? STEP_TYPE_LABEL[type] : "";
}

/** What an element is called in lists and messages: its name, else its type's. */
export function nodeTitle(node: BpmnNode): string {
  return node.name || STEP_TYPE_LABEL[node.type];
}

/** What an element that is not a step is called: its name, else its element's kind in words. */
export function otherTitle(tag: string, name: string): string {
  if (name) return name;
  const words = tag.replace(/(?<!^)(?=[A-Z])/g, " ").toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** What anything on the drawing that a connection can reach is called. */
export function endTitle(model: BpmnModel, id: string): string {
  const node = model.nodes.find((n) => n.id === id);
  if (node) return nodeTitle(node);
  const container = model.containers.find((c) => c.id === id);
  if (container) return container.name;
  const other = model.others.find((o) => o.id === id);
  if (!other) return "";
  const host = other.error ? model.nodes.find((n) => n.id === other.attachedTo) : undefined;
  if (host) return other.name ? `${nodeTitle(host)} (${other.name})` : `${nodeTitle(host)} (on failure)`;
  return otherTitle(other.tag, other.name);
}

/** The two ends of a connection in words. */
export function edgeTitle(model: BpmnModel, edge: BpmnEdge): string {
  return `${endTitle(model, edge.source)} → ${endTitle(model, edge.target)}`;
}

/** The shape with an id, whatever it is. */
export function boxOf(model: BpmnModel, id: string): Box | undefined {
  return model.nodes.find((n) => n.id === id) ?? model.containers.find((c) => c.id === id)
    ?? model.others.find((o) => o.id === id);
}

export function endType(model: BpmnModel, id: string): BpmnEndType | undefined {
  const node = model.nodes.find((n) => n.id === id);
  if (node) return node.type;
  const container = model.containers.find((c) => c.id === id);
  if (container) return container.kind === "pool" ? "pool" : undefined;
  return model.others.some((o) => o.id === id) ? "other" : undefined;
}

/** The pool a pool, lane, element or other thing is in, if any. */
export function poolOf(model: BpmnModel, id: string): string | null {
  const own = model.containers.find((c) => c.id === id);
  if (own) return own.pool;
  const held = model.nodes.find((n) => n.id === id)?.container ?? model.others.find((o) => o.id === id)?.container;
  return held ? model.containers.find((c) => c.id === held)?.pool ?? null : null;
}

export function hasPools(model: BpmnModel): boolean {
  return model.containers.some((c) => c.kind === "pool");
}

export function samePool(model: BpmnModel, source: string, target: string): boolean {
  return !hasPools(model) || poolOf(model, source) === poolOf(model, target);
}

/** The activity an error boundary event is on, or `null` for anything else. */
export function failureHost(model: BpmnModel, id: string): string | null {
  const found = model.others.find((o) => o.id === id);
  return found?.error ? found.attachedTo : null;
}

/** What a connection joins and how, as the diagram records it: one leaving an error boundary event is a failure path. */
export function recordedLink(model: BpmnModel, edge: BpmnEdge): { kind: FlowKind; source: string; target: string } {
  const host = edge.kind === "sequence" ? failureHost(model, edge.source) : null;
  return host ? { kind: "failure", source: host, target: edge.target } : edge;
}

/** The connections between steps the diagram records, a failure path as a `failure` connection from its activity. */
export function projectedLinks(model: BpmnModel): { id: string; kind: FlowKind; source: string; target: string; label: string }[] {
  const nodes = new Set(model.nodes.map((n) => n.id));
  return model.edges.flatMap((edge) => {
    const { kind, source, target } = recordedLink(model, edge);
    return nodes.has(source) && nodes.has(target) ? [{ id: edge.id, kind, source, target, label: edge.label }] : [];
  });
}

/** The kind of connection drawn between two things. */
export function kindBetween(model: BpmnModel, source: string, target: string): BpmnEdgeKind {
  const ends = [endType(model, source), endType(model, target)];
  if (ends.some((end) => ARTEFACT_TYPES.includes(end as BpmnStepType))) return "association";
  return samePool(model, source, target) ? "sequence" : "message";
}

export const centreOf = (box: Box): Point => ({ x: box.x + box.width / 2, y: box.y + box.height / 2 });

export const holds = (area: Box, point: Point): boolean =>
  point.x >= area.x && point.x <= area.x + area.width && point.y >= area.y && point.y <= area.y + area.height;

/**
 * The deepest lane, else the pool, whose area holds a point.
 *
 * @param pool Only this pool and its lanes (null for the lanes of a diagram without pools); omitted, any.
 */
export function containerAt(model: BpmnModel, point: Point, pool?: string | null): BpmnContainer | undefined {
  const found = model.containers.filter((c) => (pool === undefined || c.pool === pool) && holds(c, point));
  return found.filter((c) => c.kind === "lane").pop() ?? found.pop();
}

/** The path a connection between two things on the drawing takes. */
export function routeFor(model: BpmnModel, edge: Pick<BpmnEdge, "kind" | "source" | "target">): Point[] {
  const a = boxOf(model, edge.source);
  const b = boxOf(model, edge.target);
  if (!a || !b) return [];
  const from = endType(model, edge.source);
  const to = endType(model, edge.target);
  return route(a, b, edge.kind, {
    sourceBoundary: model.others.some((o) => o.id === edge.source && o.attachedTo !== null),
    sourceGateway: GATEWAY_TYPES.includes(from as BpmnStepType),
    targetGateway: GATEWAY_TYPES.includes(to as BpmnStepType),
    sourcePool: from === "pool",
    targetPool: to === "pool",
  });
}

const sameBox = (a: Box, b: Box) => a.x === b.x && a.y === b.y && a.width === b.width && a.height === b.height;

/** `after` with each connection's path made right for where its ends are. */
export function settle(before: BpmnModel, after: BpmnModel): BpmnModel {
  const change = (id: string) => {
    const old = boxOf(before, id);
    const now = boxOf(after, id);
    if (!old || !now || sameBox(old, now)) return null;
    return { dx: now.x - old.x, dy: now.y - old.y, resized: old.width !== now.width || old.height !== now.height };
  };
  const edges = after.edges.map((edge) => {
    const a = change(edge.source);
    const b = change(edge.target);
    if (!a && !b) return edge;
    if (a && b && !a.resized && !b.resized && a.dx === b.dx && a.dy === b.dy) {
      return { ...edge, points: edge.points.map((p) => ({ x: p.x + a.dx, y: p.y + a.dy })) };
    }
    return { ...edge, points: routeFor(after, edge) };
  });
  return { ...after, edges };
}

/** Where a new shape goes on a diagram without pools: right of the rightmost one of the lowest row, or on a new row. */
export function freePosition(nodes: readonly Box[], size: { width: number; height: number }): Point {
  if (nodes.length === 0) return ORIGIN;
  const row = (n: Box) => Math.floor((n.y + n.height / 2) / ROW_BAND);
  const last = nodes.reduce((best, n) => (
    row(n) > row(best) || (row(n) === row(best) && n.x + n.width > best.x + best.width) ? n : best
  ));
  const x = last.x + last.width + GAP;
  if (x + size.width > ROW_WIDTH) {
    return { x: Math.min(...nodes.map((n) => n.x)), y: Math.max(...nodes.map((n) => n.y + n.height)) + GAP };
  }
  return { x, y: Math.round(last.y + last.height / 2 - size.height / 2) };
}

/** The part of a pool or lane that holds its content. */
export function contentArea(container: BpmnContainer): Box {
  const { x, y, width, height } = container;
  if (container.kind !== "pool") return { x, y, width, height };
  return container.horizontal
    ? { x: x + POOL_BAND, y, width: width - POOL_BAND, height }
    : { x, y: y + POOL_BAND, width, height: height - POOL_BAND };
}

/** Where a new shape goes in a pool or lane: after what is there, else near its start. It may pass the right edge. */
export function roomIn(model: BpmnModel, container: BpmnContainer, size: { width: number; height: number }): Point {
  const area = contentArea(container);
  const inside = model.nodes.filter((n) => holds(area, centreOf(n)));
  const y = Math.round(area.y + area.height / 2 - size.height / 2);
  if (inside.length === 0) return { x: Math.round(area.x + 2 * PADDING), y };
  return { x: Math.round(Math.max(...inside.map((n) => n.x + n.width)) + GAP), y };
}

/** A pool and its lanes widened until everything in them is inside. */
export function widenToFit(model: BpmnModel, pool: string | null): BpmnModel {
  const found = model.containers.find((c) => c.id === pool);
  if (!found || !found.horizontal) return model;
  const right = Math.max(
    0, ...[...model.nodes, ...model.others].filter((n) => poolOf(model, n.id) === pool).map((n) => n.x + n.width + PADDING),
  );
  const by = right - (found.x + found.width);
  if (by <= 0) return model;
  return settle(model, {
    ...model, containers: model.containers.map((c) => (c.pool === pool ? { ...c, width: c.width + by } : c)),
  });
}

const clampInto = (area: Box, at: Point, size: { width: number; height: number }): Point => ({
  x: Math.round(Math.max(area.x, Math.min(at.x, area.x + area.width - size.width))),
  y: Math.round(Math.max(area.y, Math.min(at.y, area.y + area.height - size.height))),
});

/**
 * @param model The drawing.
 * @param type What to add.
 * @param centre Where its middle goes; omitted, the next free position.
 * @param name Its name; omitted, the type's starting name.
 * @param containerId The pool or lane to add it to; omitted, the one under `centre`, else the first pool.
 * @returns The drawing with the element, and the element's id. On a diagram with pools every element is in one.
 */
export function addNode(
  model: BpmnModel, type: BpmnStepType, centre?: Point, name = startingName(type), containerId?: string,
): { model: BpmnModel; id: string } {
  const size = BPMN_SIZES[type];
  const named = model.containers.find((c) => c.id === containerId)
    ?? (centre ? containerAt(model, centre) : undefined)
    ?? (hasPools(model) ? model.containers.find((c) => c.kind === "pool") : undefined);
  // A pool with lanes holds its content in them.
  const target = named?.kind === "pool"
    ? (centre && containerAt(model, centre, named.id)) || model.containers.find((c) => c.parent === named.id) || named
    : named;
  let at: Point;
  if (centre) {
    at = { x: Math.round(centre.x - size.width / 2), y: Math.round(centre.y - size.height / 2) };
    if (target) at = clampInto(contentArea(target), at, size);
  } else {
    at = target ? roomIn(model, target, size) : freePosition(model.nodes, size);
  }
  const id = newElementId(type.split("_").map((word) => word[0].toUpperCase() + word.slice(1)).join(""));
  const node: BpmnNode = { id, type, name, ...at, ...size, container: target?.id ?? null };
  return { model: widenToFit({ ...model, nodes: [...model.nodes, node] }, target?.pool ?? null), id };
}

/** Puts a step that is not on the drawing back on it, as an element that stands for it. */
export function placeStep(model: BpmnModel, step: Step, centre?: Point): { model: BpmnModel; id: string } {
  const type: BpmnStepType = step.step_type === "blueprint_step" ? "task" : step.step_type;
  const added = addNode(model, type, centre, step.name);
  return { id: added.id, model: { ...added.model, placed: { ...added.model.placed, [added.id]: step.id } } };
}

/** `after` without the error boundary events whose last failure path has gone since `before`. */
function withoutSpentBoundaries(before: BpmnModel, after: BpmnModel): BpmnModel {
  const used = (model: BpmnModel) => new Set(model.edges.map((e) => e.source));
  const had = used(before);
  const has = used(after);
  const others = after.others.filter((o) => !o.error || has.has(o.id) || !had.has(o.id));
  return others.length === after.others.length ? after : { ...after, others };
}

/** Removes an element, or one that is not a step, with the boundary events on it and every connection that touches them. */
export function removeNode(model: BpmnModel, id: string): BpmnModel {
  const gone = new Set([id, ...model.others.filter((o) => o.attachedTo === id).map((o) => o.id)]);
  const placed = { ...model.placed };
  delete placed[id];
  return withoutSpentBoundaries(model, {
    ...model,
    nodes: model.nodes.filter((n) => !gone.has(n.id)),
    others: model.others.filter((o) => !gone.has(o.id)),
    edges: model.edges.filter((e) => !gone.has(e.source) && !gone.has(e.target)),
    placed,
  });
}

export function renameNode(model: BpmnModel, id: string, name: string): BpmnModel {
  return { ...model, nodes: model.nodes.map((n) => (n.id === id ? { ...n, name } : n)) };
}

/** @returns The drawing with the element's type changed, or why its connections do not allow it. */
export function retypeNode(model: BpmnModel, id: string, type: BpmnStepType): { model: BpmnModel; problem: string | null } {
  if (!ACTIVITY_TYPES.includes(type) && model.others.some((o) => o.attachedTo === id)) {
    return { model, problem: "A boundary event is attached to this step, so it stays a task or sub-process." };
  }
  const of = (end: string) => (end === id ? type : endType(model, end)!);
  for (const edge of model.edges) {
    const { kind, source, target } = recordedLink(model, edge);
    if (source !== id && target !== id) continue;
    const problem = linkProblem(kind, of(source), of(target), edge.label, samePool(model, source, target));
    if (problem) return { model, problem: `${problem} Remove that connection first.` };
  }
  const nodes = model.nodes.map((n) => {
    if (n.id !== id) return n;
    const before = BPMN_SIZES[n.type];
    const after = BPMN_SIZES[type];
    if (before.width === after.width && before.height === after.height) return { ...n, type };
    return {
      ...n, type, ...after,
      x: Math.round(n.x + (n.width - after.width) / 2), y: Math.round(n.y + (n.height - after.height) / 2),
    };
  });
  return { model: settle(model, { ...model, nodes }), problem: null };
}

/**
 * Moves shapes to new places. A pool takes its lanes and content with it and a boundary event stays on its activity; an
 * element moved on its own joins the lane it lands in.
 */
export function moveNodes(model: BpmnModel, moves: readonly { id: string; x: number; y: number }[]): BpmnModel {
  const to = new Map(moves.map((m) => [m.id, { x: Math.round(m.x), y: Math.round(m.y) }]));
  const shift = new Map<string, Point>();
  for (const [id, at] of to) {
    const old = boxOf(model, id);
    if (old) shift.set(id, { x: at.x - old.x, y: at.y - old.y });
  }
  const movedPools = new Set(model.containers.filter((c) => c.kind === "pool" && shift.has(c.id)).map((c) => c.id));
  const inMovedPool = (id: string) => {
    const pool = poolOf(model, id);
    return pool && movedPools.has(pool) ? pool : null;
  };
  const placeOf = <T extends Box & { id: string }>(item: T, follows: string | null): T => {
    const own = to.get(item.id);
    if (own) return { ...item, ...own };
    const by = follows ? shift.get(follows) : undefined;
    return by ? { ...item, x: item.x + by.x, y: item.y + by.y } : item;
  };
  const moved: BpmnModel = {
    ...model,
    containers: model.containers.map((c) => placeOf(c, inMovedPool(c.id))),
    nodes: model.nodes.map((n) => placeOf(n, inMovedPool(n.id))),
    others: model.others.map((o) => placeOf(o, o.attachedTo && shift.has(o.attachedTo) ? o.attachedTo : inMovedPool(o.id))),
  };
  moved.nodes = moved.nodes.map((node) => {
    if (!to.has(node.id) || inMovedPool(node.id)) return node;
    const pool = poolOf(model, node.id);
    const found = containerAt(moved, centreOf(node), pool);
    return { ...node, container: found?.id ?? pool };
  });
  return settle(model, moved);
}

export interface Connected {
  model: BpmnModel;
  id: string | null;
  problem: string | null;
}

/** Why a failure path cannot run from an activity to a step, or `null` when it can. */
function failureProblem(model: BpmnModel, activity: string, target: string): string | null {
  const from = endType(model, activity);
  const to = endType(model, target);
  if (!from || !to || to === "other") return "A failure path leads to a step on the diagram.";
  if (activity === target) return "A failure path leads to another step.";
  return linkProblem("failure", from, to, "", samePool(model, activity, target));
}

/** The drawing with a sequence flow from an error boundary event. */
function joinFromBoundary(model: BpmnModel, boundary: string, target: string): Connected {
  const id = newElementId("Flow");
  const ends = { kind: "sequence" as const, source: boundary, target };
  return { id, problem: null, model: { ...model, edges: [...model.edges, { id, ...ends, label: "", points: routeFor(model, ends) }] } };
}

/**
 * Draws a failure path: an error boundary event on the foot of the activity and a connection from it to the target.
 *
 * @returns The drawing with the path, and the connection's id, or why it is not allowed.
 */
export function addFailurePath(model: BpmnModel, activity: string, target: string): Connected {
  const problem = failureProblem(model, activity, target);
  if (problem) return { model, id: null, problem };
  const host = model.nodes.find((n) => n.id === activity)!;
  const count = model.others.filter((o) => o.attachedTo === activity).length;
  const { width, height } = BOUNDARY_SIZE;
  // Events on one activity sit side by side from its right.
  const boundary: BpmnOther = {
    id: newElementId("BoundaryEvent"), tag: "boundaryEvent", name: "", attachedTo: activity, container: poolOf(model, activity),
    error: true, x: host.x + host.width - width - 8 - (width + 4) * (count % 3), y: host.y + host.height - height / 2,
    width, height,
  };
  return joinFromBoundary({ ...model, others: [...model.others, boundary] }, boundary.id, target);
}

/** @returns The drawing with a connection from one thing to another, and its id, or why it is not allowed. */
export function connect(model: BpmnModel, source: string, target: string): Connected {
  const host = failureHost(model, source);
  if (host) {
    const problem = failureProblem(model, host, target);
    return problem ? { model, id: null, problem } : joinFromBoundary(model, source, target);
  }
  if (model.others.some((o) => o.id === target && o.attachedTo !== null)) {
    return { model, id: null, problem: "A connection cannot lead into a boundary event." };
  }
  const from = endType(model, source);
  const to = endType(model, target);
  if (!from || !to) return { model, id: null, problem: "Both ends of a connection must be on the diagram." };
  const kind = kindBetween(model, source, target);
  const problem = linkProblem(kind, from, to, "", samePool(model, source, target));
  if (problem) return { model, id: null, problem };
  const id = newElementId({ sequence: "Flow", message: "MessageFlow", association: "Association" }[kind]);
  const edge: BpmnEdge = { id, kind, source, target, label: "", points: routeFor(model, { kind, source, target }) };
  return { id, problem: null, model: { ...model, edges: [...model.edges, edge] } };
}

export function labelEdge(model: BpmnModel, id: string, label: string): BpmnModel {
  return { ...model, edges: model.edges.map((e) => (e.id === id ? { ...e, label } : e)) };
}

/** Gives a connection the vertices a person chose between its ends. */
export function routeEdge(model: BpmnModel, id: string, vertices: readonly Point[]): BpmnModel {
  const rounded = vertices.map((p) => ({ x: Math.round(p.x), y: Math.round(p.y) }));
  return {
    ...model,
    edges: model.edges.map((edge) => {
      if (edge.id !== id) return edge;
      const a = boxOf(model, edge.source)!;
      const b = boxOf(model, edge.target)!;
      const first = rounded[0] ?? centreOf(b);
      const last = rounded[rounded.length - 1] ?? centreOf(a);
      return { ...edge, points: [sideTowards(a, first), ...rounded, sideTowards(b, last)] };
    }),
  };
}

/** Routes a connection again, discarding the path it has. */
export function resetRoute(model: BpmnModel, id: string): BpmnModel {
  return { ...model, edges: model.edges.map((e) => (e.id === id ? { ...e, points: routeFor(model, e) } : e)) };
}

export function removeEdge(model: BpmnModel, id: string): BpmnModel {
  return withoutSpentBoundaries(model, { ...model, edges: model.edges.filter((e) => e.id !== id) });
}

/** The part of a drawing a save sends, as comparable text. */
export function modelSignature(model: BpmnModel): string {
  const byId = <T extends { id: string }>(items: readonly T[]) => [...items].sort((a, b) => a.id.localeCompare(b.id));
  return JSON.stringify([
    byId(model.nodes), byId(model.edges), byId(model.containers), byId(model.others), Object.entries(model.placed).sort(),
  ]);
}
