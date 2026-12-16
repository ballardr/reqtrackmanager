/**
 * Module: modules/workflow_capture/bpmnCanvas
 *
 * The BPMN view as the shared graph canvas draws it: the pools, lanes, steps, automatic start and end events, error
 * boundary events and connections of one level of a workflow, from `layoutBpmn`'s result.
 *
 * Design decisions:
 * - Every shape is a marker node (the canvas draws the notation and no box of its own); a pool or lane is a canvas
 *   container the person cannot move or resize, because the layout places it.
 * - A step is a child of its pool, not of its lane, and may be dragged past the pool's edge or into another pool: the pool
 *   grows to hold it, or the step joins the pool it is dropped in.
 * - A failure connection starts at its error boundary event, which is a node of its own named `boundary:<flow id>`. It is
 *   dragged along the edges of its activity (`BpmnView` snaps it to the nearest one).
 * - An automatic start or end event can be moved but not connected to; it stands for the process's edge and is replaced
 *   by an explicit event step. Its place is stored for the process, not as a step.
 *
 * Dependencies: `bpmnShapes`, `layoutBpmn`, `components/GraphCanvas` types, `components/graphAttachPoints`.
 */
import type { GraphCanvasEdge, GraphCanvasNode, GraphMarkerText } from "../../components/GraphCanvas";
import { SIDE_POINTS } from "../../components/graphAttachPoints";
import { DRAWN_EVENT_LABEL, isDrawnActivity } from "./bpmnNotation";
import { errorBoundarySvg, labelPlace, shapeSvg } from "./bpmnShapes";
import { AUTO_PREFIX } from "./drawingPlaces";
import type { LayoutContentIn, LayoutOut } from "./layoutBpmn";
import type { DrawnType } from "./outline";
import { STEP_TYPE_LABEL, type StepType } from "./types";

const INK = "#64748b";
export const BOUNDARY_PREFIX = "boundary:";
/** What a step that nothing connects is marked with, in the drawing and the outline. */
export const NOT_CONNECTED = "Not connected";

/** Whether a canvas id is an automatic start or end event. */
export const isAutomatic = (id: string): boolean => id.startsWith(AUTO_PREFIX);

/** The flow an error boundary event's id stands for, or `null` for any other id. */
export const boundaryFlowOf = (id: string): string | null => (id.startsWith(BOUNDARY_PREFIX) ? id.slice(BOUNDARY_PREFIX.length) : null);

/** The accessible name of a shape: what it is called and what it is. */
export function shapeName(name: string, type: DrawnType): string {
  const kind = type === "call_activity" ? "Call activity" : type === "sub_process" ? "Sub-process"
    : DRAWN_EVENT_LABEL[type] ?? STEP_TYPE_LABEL[type as StepType];
  return name && name !== kind ? `${name} (${kind})` : kind;
}

const markerText = (type: DrawnType, name: string, width: number, height: number): GraphMarkerText | undefined => {
  const { lines, block } = labelPlace(type, name, width, height);
  if (lines.length === 0) return undefined;
  return block ? { lines, onFill: false, block } : { lines, onFill: false };
};

/**
 * @param laid The layout of one level.
 * @param content The layout's input, which names each pool and lane and says what each step is drawn as.
 * @param notConnected The ids of the steps no connection reaches or leaves; each is flagged.
 */
export function canvasNodes(laid: LayoutOut, content: LayoutContentIn, notConnected: ReadonlySet<string> = new Set()): GraphCanvasNode[] {
  const nodes: GraphCanvasNode[] = [];
  const poolIds = new Set(laid.pools.map((p) => p.id));
  for (const pool of laid.pools) {
    nodes.push({
      id: pool.id, label: pool.name, x: pool.x, y: pool.y, width: pool.width, height: pool.height, container: true,
      titleSide: "left", titleRule: true, movable: false, resizable: false, connectable: false,
    });
  }
  const poolOfLane = new Map(content.lanes.map((l) => [l.id, l.pool_id]));
  for (const lane of laid.lanes) {
    const pool = poolOfLane.get(lane.id) ?? null;
    nodes.push({
      id: lane.id, label: lane.name, x: lane.x, y: lane.y, width: lane.width, height: lane.height, container: true,
      titleSide: "left", titleRule: false, movable: false, resizable: false, connectable: false,
      parentId: pool && poolIds.has(pool) ? pool : undefined,
    });
  }
  const poolOfStep = new Map(content.steps.map((s) => [s.id, s.pool_id]));
  for (const step of laid.steps) {
    const automatic = isAutomatic(step.id);
    const pool = poolOfStep.get(step.id) ?? null;
    const below = !isDrawnActivity(step.type) && step.type !== "annotation" && step.name !== "";
    nodes.push({
      id: step.id,
      label: automatic ? (step.type === "start_event" ? "Start (automatic)" : "End (automatic)")
        : notConnected.has(step.id) ? `${shapeName(step.name, step.type)} – ${NOT_CONNECTED}` : shapeName(step.name, step.type),
      flag: notConnected.has(step.id) ? NOT_CONNECTED : undefined,
      x: step.x, y: step.y, width: step.width, height: step.height, marker: true,
      symbolSvg: shapeSvg(step.type, step.width, step.height, step.trigger),
      markerText: markerText(step.type, step.name, step.width, step.height),
      attachPoints: below ? SIDE_POINTS.filter((point) => point !== "bottom") : SIDE_POINTS,
      movable: true, connectable: !automatic, leavesParent: true,
      parentId: pool && poolIds.has(pool) ? pool : undefined,
    });
  }
  for (const boundary of laid.boundaries) {
    const flow = content.flows.find((f) => f.id === boundary.flow_id);
    const pool = poolOfStep.get(boundary.step_id) ?? null;
    nodes.push({
      id: `${BOUNDARY_PREFIX}${boundary.flow_id}`, label: flow?.label ? `Error boundary event: ${flow.label}` : "Error boundary event",
      x: boundary.x, y: boundary.y, width: boundary.width, height: boundary.height, marker: true,
      symbolSvg: errorBoundarySvg(boundary.width, boundary.height, boundary.symbol), movable: true,
      leavesParent: true, connectable: false, parentId: pool && poolIds.has(pool) ? pool : undefined,
    });
  }
  return nodes;
}

export function canvasEdges(laid: LayoutOut, content: LayoutContentIn): GraphCanvasEdge[] {
  const types = new Map(content.steps.map((s) => [s.id, s.type]));
  const boundary = new Set(laid.boundaries.map((b) => b.flow_id));
  return laid.flows.map((flow) => {
    const data = types.get(flow.source) === "data_object" || types.get(flow.target) === "data_object";
    const last = flow.points[flow.points.length - 1];
    return {
      id: flow.id,
      source: boundary.has(flow.id) ? `${BOUNDARY_PREFIX}${flow.id}` : flow.source,
      target: flow.target,
      label: flow.label || undefined,
      color: INK,
      dashPattern: flow.kind === "message" ? "6 4" : flow.kind === "association" ? "2 3" : undefined,
      direction: flow.kind !== "association" || data ? "forward" : "none",
      startDecoration: flow.kind === "message" ? "circle" : undefined,
      endDecoration: flow.kind === "message" ? "open-arrow" : undefined,
      sourceAt: { x: flow.points[0][0], y: flow.points[0][1] },
      targetAt: { x: last[0], y: last[1] },
      points: flow.points.slice(1, -1).map(([x, y]) => ({ x, y })),
      routable: false,
    };
  });
}
