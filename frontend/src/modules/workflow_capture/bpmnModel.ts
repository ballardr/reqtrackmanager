/**
 * Module: modules/workflow_capture/bpmnModel
 *
 * What the BPMN editor edits: the elements of one diagram and their connections, as plain values, and every change a
 * person can make to them. `bpmnXml` reads a document into this shape and writes it back.
 *
 * Responsibilities:
 * - Add, rename, retype, move and remove elements; connect them and change connections; put a step that is not on the
 *   drawing back on it.
 * - Say which connections BPMN notation allows (`linkProblem`).
 *
 * Design decisions:
 * - Pure functions returning new values, so undo and redo keep whole values.
 * - An element's name may be empty: BPMN draws an unnamed event or gateway with no label, and its step then takes the
 *   type's name.
 * - `linkProblem` and `BPMN_SIZES` are the same rules as `backend/app/modules/workflow_capture/bpmn_xml.py`, and
 *   `bpmnCases.json` holds the cases both are tested against.
 *
 * Dependencies: none beyond this module's types.
 */
import { FLOW_KIND_LABEL, STEP_TYPE_LABEL, type FlowKind, type Step, type StepType } from "./types";

/** The step types BPMN draws: every type but a service blueprint's cell. */
export type BpmnStepType = Exclude<StepType, "blueprint_step">;
export type BpmnEdgeKind = "sequence" | "association";

export interface Point {
  x: number;
  y: number;
}

export interface BpmnNode {
  id: string;
  type: BpmnStepType;
  name: string;
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface BpmnEdge {
  id: string;
  kind: BpmnEdgeKind;
  source: string;
  target: string;
  label: string;
  /** The vertices between the two ends. */
  points: Point[];
}

export interface BpmnModel {
  nodes: BpmnNode[];
  edges: BpmnEdge[];
  /** `{element id: step id}` of the steps put back on the drawing since it was last saved. */
  placed: Record<string, string>;
}

export const ACTIVITY_TYPES: readonly BpmnStepType[] = [
  "task", "user_task", "service_task", "manual_task", "send_task", "receive_task", "call_activity", "sub_process",
];
export const EVENT_TYPES: readonly BpmnStepType[] = ["start_event", "intermediate_event", "end_event"];
export const GATEWAY_TYPES: readonly BpmnStepType[] = ["exclusive_gateway", "parallel_gateway", "inclusive_gateway"];
export const ARTEFACT_TYPES: readonly BpmnStepType[] = ["data_object", "annotation"];

/** The types in the order menus offer them, by group. */
export const BPMN_TYPE_GROUPS: readonly { group: string; types: readonly BpmnStepType[] }[] = [
  { group: "Activities", types: ACTIVITY_TYPES },
  { group: "Events", types: EVENT_TYPES },
  { group: "Gateways", types: GATEWAY_TYPES },
  { group: "Data and notes", types: ARTEFACT_TYPES },
];

export const BPMN_TYPES: readonly BpmnStepType[] = BPMN_TYPE_GROUPS.flatMap((g) => g.types);

const ACTIVITY_SIZE = { width: 120, height: 80 };
const EVENT_SIZE = { width: 36, height: 36 };
const GATEWAY_SIZE = { width: 50, height: 50 };

/** The size a new element of a type is drawn at. */
export const BPMN_SIZES: Record<BpmnStepType, { width: number; height: number }> = {
  task: ACTIVITY_SIZE, user_task: ACTIVITY_SIZE, service_task: ACTIVITY_SIZE, manual_task: ACTIVITY_SIZE,
  send_task: ACTIVITY_SIZE, receive_task: ACTIVITY_SIZE, call_activity: ACTIVITY_SIZE, sub_process: ACTIVITY_SIZE,
  start_event: EVENT_SIZE, intermediate_event: EVENT_SIZE, end_event: EVENT_SIZE,
  exclusive_gateway: GATEWAY_SIZE, parallel_gateway: GATEWAY_SIZE, inclusive_gateway: GATEWAY_SIZE,
  data_object: { width: 36, height: 50 }, annotation: { width: 140, height: 50 },
};

const ORIGIN = { x: 160, y: 120 };
const GAP = 60;
const ROW_WIDTH = 1400;
const ROW_BAND = 200;

/** The most elements and connections one diagram holds. */
export const MAX_NODES = 500;
export const MAX_EDGES = 1000;

export const EMPTY_MODEL: BpmnModel = { nodes: [], edges: [], placed: {} };

/** @returns Why BPMN notation does not allow this connection, or `null` when it does. */
export function linkProblem(kind: FlowKind, source: StepType, target: StepType, label = ""): string | null {
  const ends = [source, target];
  if (kind === "sequence") {
    return ends.includes("annotation") || ends.includes("data_object")
      ? "An annotation or data object is joined with an association, not a sequence connection."
      : null;
  }
  if (kind === "association") {
    if (label) return "BPMN gives an association no label.";
    if (ends.includes("annotation")) return null;
    if (ends.includes("data_object") && ends.some((end) => ACTIVITY_TYPES.includes(end as BpmnStepType))) return null;
    return "An association joins an annotation to a step, or a data object to a task or sub-process.";
  }
  return `A BPMN diagram has no ${FLOW_KIND_LABEL[kind].toLowerCase()} connections.`;
}

/** The kind of connection drawn between two types. */
export function kindBetween(source: BpmnStepType, target: BpmnStepType): BpmnEdgeKind {
  return ARTEFACT_TYPES.includes(source) || ARTEFACT_TYPES.includes(target) ? "association" : "sequence";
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

/** The two ends of a connection in words. */
export function edgeTitle(model: BpmnModel, edge: BpmnEdge): string {
  const name = (id: string) => {
    const node = model.nodes.find((n) => n.id === id);
    return node ? nodeTitle(node) : "";
  };
  return `${name(edge.source)} → ${name(edge.target)}`;
}

/** Where a new shape goes: right of the rightmost one of the lowest row, or on a new row when that is far across. */
export function freePosition(nodes: readonly BpmnNode[], size: { width: number; height: number }): Point {
  if (nodes.length === 0) return ORIGIN;
  const row = (n: BpmnNode) => Math.floor((n.y + n.height / 2) / ROW_BAND);
  const last = nodes.reduce((best, n) => (
    row(n) > row(best) || (row(n) === row(best) && n.x + n.width > best.x + best.width) ? n : best
  ));
  const x = last.x + last.width + GAP;
  if (x + size.width > ROW_WIDTH) {
    return { x: Math.min(...nodes.map((n) => n.x)), y: Math.max(...nodes.map((n) => n.y + n.height)) + GAP };
  }
  return { x, y: Math.round(last.y + last.height / 2 - size.height / 2) };
}

/**
 * @param model The drawing.
 * @param type What to add.
 * @param centre Where its middle goes; omitted, the next free position.
 * @param name Its name; omitted, the type's starting name.
 * @returns The drawing with the element, and the element's id.
 */
export function addNode(model: BpmnModel, type: BpmnStepType, centre?: Point, name = startingName(type)): { model: BpmnModel; id: string } {
  const size = BPMN_SIZES[type];
  const at = centre
    ? { x: Math.round(centre.x - size.width / 2), y: Math.round(centre.y - size.height / 2) }
    : freePosition(model.nodes, size);
  const id = newElementId(type.split("_").map((word) => word[0].toUpperCase() + word.slice(1)).join(""));
  return { model: { ...model, nodes: [...model.nodes, { id, type, name, ...at, ...size }] }, id };
}

/** Puts a step that is not on the drawing back on it, as an element that stands for it. */
export function placeStep(model: BpmnModel, step: Step, centre?: Point): { model: BpmnModel; id: string } {
  const type: BpmnStepType = step.step_type === "blueprint_step" ? "task" : step.step_type;
  const added = addNode(model, type, centre, step.name);
  return { id: added.id, model: { ...added.model, placed: { ...added.model.placed, [added.id]: step.id } } };
}

/** Removes an element with every connection that touches it. */
export function removeNode(model: BpmnModel, id: string): BpmnModel {
  const placed = { ...model.placed };
  delete placed[id];
  return {
    nodes: model.nodes.filter((n) => n.id !== id),
    edges: model.edges.filter((e) => e.source !== id && e.target !== id),
    placed,
  };
}

export function renameNode(model: BpmnModel, id: string, name: string): BpmnModel {
  return { ...model, nodes: model.nodes.map((n) => (n.id === id ? { ...n, name } : n)) };
}

/** @returns The drawing with the element's type changed, or why its connections do not allow it. */
export function retypeNode(model: BpmnModel, id: string, type: BpmnStepType): { model: BpmnModel; problem: string | null } {
  const types = new Map(model.nodes.map((n) => [n.id, n.id === id ? type : n.type]));
  for (const edge of model.edges) {
    if (edge.source !== id && edge.target !== id) continue;
    const problem = linkProblem(edge.kind, types.get(edge.source)!, types.get(edge.target)!, edge.label);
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
  return { model: { ...model, nodes }, problem: null };
}

export function moveNodes(model: BpmnModel, moves: readonly { id: string; x: number; y: number }[]): BpmnModel {
  const to = new Map(moves.map((m) => [m.id, m]));
  return {
    ...model,
    nodes: model.nodes.map((n) => {
      const move = to.get(n.id);
      return move ? { ...n, x: Math.round(move.x), y: Math.round(move.y) } : n;
    }),
  };
}

/** @returns The drawing with a connection from one element to another, and its id, or why it is not allowed. */
export function connect(model: BpmnModel, source: string, target: string): { model: BpmnModel; id: string | null; problem: string | null } {
  const types = new Map(model.nodes.map((n) => [n.id, n.type]));
  const from = types.get(source);
  const to = types.get(target);
  if (!from || !to) return { model, id: null, problem: "Both ends of a connection must be on the diagram." };
  const kind = kindBetween(from, to);
  const problem = linkProblem(kind, from, to);
  if (problem) return { model, id: null, problem };
  const id = newElementId(kind === "sequence" ? "Flow" : "Association");
  return { id, problem: null, model: { ...model, edges: [...model.edges, { id, kind, source, target, label: "", points: [] }] } };
}

export function labelEdge(model: BpmnModel, id: string, label: string): BpmnModel {
  return { ...model, edges: model.edges.map((e) => (e.id === id ? { ...e, label } : e)) };
}

export function routeEdge(model: BpmnModel, id: string, points: readonly Point[]): BpmnModel {
  const rounded = points.map((p) => ({ x: Math.round(p.x), y: Math.round(p.y) }));
  return { ...model, edges: model.edges.map((e) => (e.id === id ? { ...e, points: rounded } : e)) };
}

export function removeEdge(model: BpmnModel, id: string): BpmnModel {
  return { ...model, edges: model.edges.filter((e) => e.id !== id) };
}

/** The part of a drawing a save sends, as comparable text. */
export function modelSignature(model: BpmnModel): string {
  const byId = <T extends { id: string }>(items: readonly T[]) => [...items].sort((a, b) => a.id.localeCompare(b.id));
  return JSON.stringify([byId(model.nodes), byId(model.edges), Object.entries(model.placed).sort()]);
}
