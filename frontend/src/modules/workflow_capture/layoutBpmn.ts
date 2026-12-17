/**
 * Module: modules/workflow_capture/layoutBpmn
 *
 * Where everything of a workflow's BPMN view is drawn: the pools and lanes, the box of each step, the error boundary
 * events of failure paths and the path of each connection.
 *
 * Responsibilities: `layout`, a pure function of one level of the outline (the steps of one parent, with the connections
 * between them), and `bpmnContent`, which builds that input from a resolved `WorkflowContent`.
 *
 * Design decisions:
 * - The browser and the server (`backend/app/modules/workflow_capture/layout_bpmn.py`) apply one set of rules, checked
 *   against one file of cases (`bpmnLayoutCases.json`), so a screen, a download and a report draw the same picture. Every
 *   number is a whole number and every tie is broken by outline order, so the two agree exactly.
 * - Steps are layered left to right in each pool by longest path from the process start over sequence and failure
 *   connections; a cycle is cut where a depth-first walk meets a step it is still inside. A note or data object takes the
 *   layer of the step it is joined to, else of the step before it.
 * - Every pool has the same width and its layers start at the same distance from its edge. A step sits in the band of its
 *   lane; steps of one lane and layer are stacked in outline order and centred in the band. Pools are stacked top to bottom.
 * - A step with a saved position is placed there and takes no part in stacking; nothing else moves because of it. A step in a
 *   pool is kept clear of the pool's name strip and top edge, and the pools (all one width) and the pool's last band grow to
 *   hold it, so a connection to it always meets a shape inside its pool.
 * - A failure connection leaves an error boundary event on an edge of its activity; one event per connection. An event a
 *   person has not moved is on the bottom edge, the events without a place spread along it. A place (`boundary`: `side`,
 *   `offset`) is the edge and the distance of the event's centre along it from the left (top and bottom) or the top (left and
 *   right), kept within the edge.
 * - Connections are routed with `bpmnRouting.route`; `connectionSeparation.separate` then gives each its own place on a
 *   side and its own track, as the workflow's `connection_routing` says (`merge` when omitted).
 *
 * Dependencies: `bpmnNotation`, `bpmnRouting`, `connectionSeparation`, `outline`.
 */
import {
  BOTTOM_MARKED, BOUNDARY_CLEARANCE, BOUNDARY_SIZE, BPMN_SIZES, DRAWN_EVENT_TYPES, GATEWAY_TYPES, isDrawnActivity, SIGN_CLEARANCE, type PlainType,
} from "./bpmnNotation";
import { route, type BoundarySide } from "./bpmnRouting";
import { autoKey, boundaryKey, type BoundaryPlace } from "./drawingPlaces";
import { separate, type Connection, type Outline } from "./connectionSeparation";
import { OUTSIDE_THE_FLOW, derivedType, type DrawnType } from "./outline";
import type { BoundaryPosition, BoundarySymbol, ConnectionRouting, EventTrigger, WorkflowContent } from "./types";

const COLUMN = 120;
const LAYER_GAP = 60;
const PAD_X = 30;
const PAD_Y = 30;
const STACK_GAP = 30;
const MIN_BAND = 100;
const POOL_STRIP = 30;
const LANE_STRIP = 30;
const POOL_GAP = 40;
const STRIPS = POOL_STRIP + LANE_STRIP;

export type LayoutFlowKind = "sequence" | "message" | "association" | "failure";

export interface LayoutStepIn {
  id: string;
  name: string;
  type: DrawnType;
  /** An event's marker; absent for any other step and for `none`. */
  trigger?: EventTrigger;
  pool_id: string | null;
  lane_id: string | null;
  x: number | null;
  y: number | null;
  width?: number;
  height?: number;
}

export interface LayoutFlowIn {
  id: string;
  source: string;
  target: string;
  kind: LayoutFlowKind;
  label: string;
  /** Where a person put the error boundary event of a failure connection. */
  boundary?: BoundaryPlace;
}

export interface LayoutContentIn {
  pools: { id: string; name: string }[];
  lanes: { id: string; name: string; pool_id: string | null }[];
  steps: LayoutStepIn[];
  flows: LayoutFlowIn[];
  /** How connections share a side of a shape; `merge` when omitted. */
  connection_routing?: ConnectionRouting;
  /** Whether error boundary events are centred on the edge of their activity or outside it; `on_edge` when omitted. */
  boundary_position?: BoundaryPosition;
  /** The mark of an error boundary event; `cross` when omitted. */
  boundary_symbol?: BoundarySymbol;
}

export interface Placed {
  id: string;
  name: string;
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface LayoutOut {
  width: number;
  height: number;
  pools: Placed[];
  lanes: Placed[];
  steps: (Placed & { type: DrawnType; trigger?: EventTrigger })[];
  boundaries: { flow_id: string; step_id: string; side: BoundarySide; symbol: BoundarySymbol; x: number; y: number; width: number; height: number }[];
  flows: { id: string; kind: LayoutFlowKind; source: string; target: string; label: string; points: [number, number][] }[];
}

type Box = [number, number, number, number];
const NOT_IN_THE_FLOW: readonly string[] = OUTSIDE_THE_FLOW;
const LAYERING: readonly string[] = ["sequence", "failure"];
const sizeOf = (step: LayoutStepIn): [number, number] =>
  step.width && step.height ? [step.width, step.height] : [BPMN_SIZES[step.type].width, BPMN_SIZES[step.type].height];

/** The layer of each step of one pool, from 0. */
function layersOf(steps: readonly LayoutStepIn[], flows: LayoutContentIn["flows"]): Map<string, number> {
  const order = new Map(steps.map((step, number) => [step.id, number]));
  const taking = steps.filter((s) => !NOT_IN_THE_FLOW.includes(s.type)).map((s) => s.id);
  const following = new Map<string, string[]>(taking.map((id) => [id, []]));
  const incoming = new Map<string, number>(taking.map((id) => [id, 0]));
  const seen = new Set<string>();
  for (const flow of flows) {
    const { source, target } = flow;
    if (!LAYERING.includes(flow.kind) || !following.has(source) || !incoming.has(target) || source === target) continue;
    const key = `${source}\u0000${target}`;
    if (seen.has(key)) continue;
    seen.add(key);
    following.get(source)?.push(target);
    incoming.set(target, (incoming.get(target) ?? 0) + 1);
  }
  for (const targets of following.values()) targets.sort((a, b) => (order.get(a) ?? 0) - (order.get(b) ?? 0));

  const state = new Map<string, number>();
  const finished: string[] = [];
  const kept: [string, string][] = [];
  const roots = [...taking.filter((id) => incoming.get(id) === 0), ...taking.filter((id) => incoming.get(id) !== 0)];
  for (const root of roots) {
    if (state.has(root)) continue;
    state.set(root, 1);
    const stack: { node: string; next: number }[] = [{ node: root, next: 0 }];
    while (stack.length > 0) {
      const top = stack[stack.length - 1];
      const targets = following.get(top.node) ?? [];
      let advanced = false;
      while (top.next < targets.length) {
        const target = targets[top.next];
        top.next += 1;
        if (state.get(target) === 1) continue;
        kept.push([top.node, target]);
        if (!state.has(target)) {
          state.set(target, 1);
          stack.push({ node: target, next: 0 });
          advanced = true;
          break;
        }
      }
      if (!advanced) {
        state.set(top.node, 2);
        finished.push(top.node);
        stack.pop();
      }
    }
  }
  const layer = new Map<string, number>(taking.map((id) => [id, 0]));
  const arriving = new Map<string, string[]>(taking.map((id) => [id, []]));
  for (const [source, target] of kept) arriving.get(target)?.push(source);
  for (const node of [...finished].reverse()) {
    layer.set(node, Math.max(0, ...(arriving.get(node) ?? []).map((source) => (layer.get(source) ?? 0) + 1)));
  }

  const joined = new Map<string, string>();
  for (const flow of flows) {
    if (flow.kind !== "association") continue;
    for (const [note, other] of [[flow.source, flow.target], [flow.target, flow.source]]) {
      const at = order.get(note);
      if (at !== undefined && NOT_IN_THE_FLOW.includes(steps[at].type) && layer.has(other) && !joined.has(note)) {
        joined.set(note, other);
      }
    }
  }
  let previous = 0;
  for (const step of steps) {
    if (NOT_IN_THE_FLOW.includes(step.type)) {
      const other = joined.get(step.id);
      layer.set(step.id, other !== undefined ? layer.get(other) ?? 0 : previous);
    } else {
      previous = layer.get(step.id) ?? 0;
    }
  }
  return layer;
}

const placed = (step: LayoutStepIn): boolean => step.x !== null && step.y !== null;

/** A placed step's top left corner in the coordinates of its pool: its saved position, clear of the name strip and top edge. */
const placedOrigin = (step: LayoutStepIn): [number, number] => [Math.max(POOL_STRIP, step.x as number), Math.max(0, step.y as number)];

/**
 * The distances along an edge of `count` events that have no place, spread evenly. On an edge that carries a marker at its
 * middle (`avoidCentre`) one slot more is spread and the one nearest the middle is left empty.
 */
function defaultOffsets(length: number, count: number, avoidCentre: boolean): number[] {
  if (count === 0) return [];
  const slots = avoidCentre ? count + 1 : count;
  const spots = Array.from({ length: slots }, (_, i) => Math.floor((length * (i + 1)) / (slots + 1)));
  if (avoidCentre) {
    let nearest = 0;
    spots.forEach((spot, i) => {
      if (Math.abs(spot - Math.floor(length / 2)) < Math.abs(spots[nearest] - Math.floor(length / 2))) nearest = i;
    });
    spots.splice(nearest, 1);
  }
  return spots;
}

/** An event's distance along an edge, kept clear of the corners (and of an activity's sign on its top edge). */
function keepOffCorners(offset: number, length: number, side: BoundarySide, type: DrawnType): number {
  const reach = Math.floor(BOUNDARY_SIZE.width / 2) + BOUNDARY_CLEARANCE;
  const low = reach + (side === "top" && isDrawnActivity(type) ? SIGN_CLEARANCE : 0);
  if (length < low + reach) return Math.floor(length / 2);
  return Math.min(Math.max(low, offset), length - reach);
}

/** Where a level of a workflow's BPMN view is drawn. */
export function layout(content: LayoutContentIn): LayoutOut {
  const { pools, lanes, steps, flows } = content;
  const poolIds = new Set(pools.map((p) => p.id));
  const lanePool = new Map(lanes.map((lane) => [lane.id, lane.pool_id !== null && poolIds.has(lane.pool_id) ? lane.pool_id : null]));
  const keys: (string | null)[] = [null, ...pools.map((p) => p.id)];
  const byPool = new Map<string | null, LayoutStepIn[]>(keys.map((key) => [key, []]));
  for (const step of steps) byPool.get(step.pool_id !== null && poolIds.has(step.pool_id) ? step.pool_id : null)?.push(step);

  const layers = new Map<string, number>();
  for (const key of keys) {
    const group = byPool.get(key) ?? [];
    const ids = new Set(group.map((s) => s.id));
    const own = flows.filter((f) => ids.has(f.source) || ids.has(f.target));
    for (const [id, layer] of layersOf(group, own)) layers.set(id, layer);
  }

  const rowsOf = (key: string | null) => {
    const own = lanes.filter((lane) => lanePool.get(lane.id) === key);
    const ownIds = new Set(own.map((lane) => lane.id));
    const group = byPool.get(key) ?? [];
    const loose = group.filter((s) => s.lane_id === null || !ownIds.has(s.lane_id));
    if (own.length === 0) return [{ lane: null as (typeof lanes)[number] | null, steps: group }];
    const found: { lane: (typeof lanes)[number] | null; steps: LayoutStepIn[] }[] = [];
    if (loose.length > 0) found.push({ lane: null, steps: loose });
    for (const lane of own) found.push({ lane, steps: group.filter((s) => s.lane_id === lane.id) });
    return found;
  };
  const stacksOf = (row: { steps: LayoutStepIn[] }) => {
    const found = new Map<number, LayoutStepIn[]>();
    for (const step of row.steps) {
      if (placed(step)) continue;
      const layer = layers.get(step.id) ?? 0;
      found.set(layer, [...(found.get(layer) ?? []), step]);
    }
    return found;
  };
  const stackHeight = (stack: readonly LayoutStepIn[]) => stack.reduce((sum, s) => sum + sizeOf(s)[1], 0) + STACK_GAP * (stack.length - 1);
  const layerCount = (key: string | null) => {
    const unplaced = (byPool.get(key) ?? []).filter((s) => !placed(s)).map((s) => layers.get(s.id) ?? 0);
    return Math.max(-1, ...unplaced) + 1;
  };

  const widest = Math.max(0, ...keys.map(layerCount));
  const column: number[] = new Array(Math.max(1, widest)).fill(COLUMN);
  for (const step of steps) {
    if (!placed(step)) {
      const layer = layers.get(step.id) ?? 0;
      column[layer] = Math.max(column[layer], sizeOf(step)[0]);
    }
  }
  const start = column.map((_, number) => column.slice(0, number).reduce((a, b) => a + b, 0) + LAYER_GAP * number);
  const contentWidth = start[start.length - 1] + column[column.length - 1];

  const outPools: Placed[] = [];
  const outLanes: Placed[] = [];
  const boxes = new Map<string, Box>();
  let top = 0;
  // Every pool is as wide as the widest content, which includes a placed step and the margin beyond it.
  const width = Math.max(
    STRIPS + 2 * PAD_X + contentWidth,
    ...keys.flatMap((key) => (key === null ? [] : (byPool.get(key) ?? []).filter(placed).map((s) => placedOrigin(s)[0] + sizeOf(s)[0] + PAD_X))),
  );
  for (const key of keys) {
    const group = byPool.get(key) ?? [];
    const rows = rowsOf(key);
    if (key === null && group.length === 0 && !lanes.some((lane) => lanePool.get(lane.id) === null)) continue;
    const left = STRIPS + PAD_X;
    const heights = rows.map((row) => Math.max(MIN_BAND, 2 * PAD_Y + Math.max(0, ...[...stacksOf(row).values()].map(stackHeight))));
    if (key !== null) {
      // The last band grows to hold a placed step and the margin below it.
      const reach = Math.max(0, ...group.filter(placed).map((s) => placedOrigin(s)[1] + sizeOf(s)[1] + PAD_Y));
      heights[heights.length - 1] += Math.max(0, reach - heights.reduce((a, b) => a + b, 0));
    }
    const height = heights.reduce((a, b) => a + b, 0);
    if (key !== null) {
      outPools.push({ id: key, name: pools.find((p) => p.id === key)?.name ?? "", x: 0, y: top, width, height });
    }
    let bandTop = top;
    rows.forEach((row, index) => {
      const band = heights[index];
      if (row.lane !== null) {
        const x = key !== null ? POOL_STRIP : 0;
        outLanes.push({ id: row.lane.id, name: row.lane.name, x, y: bandTop, width: width - x, height: band });
      }
      for (const [layer, stack] of [...stacksOf(row)].sort((a, b) => a[0] - b[0])) {
        let y = bandTop + Math.floor((band - stackHeight(stack)) / 2);
        for (const step of stack) {
          const [w, h] = sizeOf(step);
          boxes.set(step.id, [left + start[layer] + Math.floor((column[layer] - w) / 2), y, w, h]);
          y += h + STACK_GAP;
        }
      }
      bandTop += band;
    });
    for (const step of group) {
      if (placed(step)) {
        const [w, h] = sizeOf(step);
        const [x, y] = key === null ? [step.x as number, step.y as number] : placedOrigin(step);
        boxes.set(step.id, [x, top + y, w, h]);
      }
    }
    top += height + POOL_GAP;
  }

  const outSteps = steps.map((step) => {
    const [x, y, width, height] = boxes.get(step.id) as Box;
    return { id: step.id, name: step.name, type: step.type, ...(step.trigger && step.trigger !== "none" ? { trigger: step.trigger } : {}), x, y, width, height };
  });

  const failing = new Map<string, LayoutContentIn["flows"]>();
  for (const flow of flows) {
    if (flow.kind === "failure" && boxes.has(flow.source) && boxes.has(flow.target)) {
      failing.set(flow.source, [...(failing.get(flow.source) ?? []), flow]);
    }
  }
  const types = new Map<string, DrawnType>(steps.map((s) => [s.id, s.type]));
  const outside = content.boundary_position === "outside";
  const symbol: BoundarySymbol = content.boundary_symbol ?? "cross";
  const boundaryBoxes = new Map<string, Box>();
  const boundarySides = new Map<string, BoundarySide>();
  const outBoundaries: LayoutOut["boundaries"] = [];
  for (const [source, handled] of failing) {
    const [x, y, w, h] = boxes.get(source) as Box;
    const { width: bw, height: bh } = BOUNDARY_SIZE;
    const spread = handled.filter((f) => !f.boundary);
    const spots = defaultOffsets(w, spread.length, BOTTOM_MARKED.includes(types.get(source) as DrawnType));
    for (const flow of handled) {
      let side: BoundarySide = "bottom";
      let offset: number;
      if (flow.boundary) {
        side = flow.boundary.side;
        offset = flow.boundary.offset;
      } else {
        offset = spots[spread.indexOf(flow)];
      }
      offset = keepOffCorners(offset, side === "left" || side === "right" ? h : w, side, types.get(source) as DrawnType);
      let cx = side === "top" || side === "bottom" ? x + offset : side === "left" ? x : x + w;
      let cy = side === "left" || side === "right" ? y + offset : side === "top" ? y : y + h;
      if (outside) {
        cx += side === "left" ? -Math.floor(bw / 2) : side === "right" ? Math.floor(bw / 2) : 0;
        cy += side === "top" ? -Math.floor(bh / 2) : side === "bottom" ? Math.floor(bh / 2) : 0;
      }
      const box: Box = [cx - Math.floor(bw / 2), cy - Math.floor(bh / 2), bw, bh];
      boundaryBoxes.set(flow.id, box);
      boundarySides.set(flow.id, side);
      outBoundaries.push({ flow_id: flow.id, step_id: source, side, symbol, x: box[0], y: box[1], width: bw, height: bh });
    }
  }

  const toBox = ([x, y, width, height]: Box) => ({ x, y, width, height });
  const outlineOf = (type: DrawnType | undefined): Outline =>
    GATEWAY_TYPES.includes(type as PlainType) ? "diamond" : DRAWN_EVENT_TYPES.includes(type as DrawnType) ? "circle" : "rect";
  const routed: Connection[] = [];
  for (const flow of flows) {
    const { source, target } = flow;
    if (!boxes.has(source) || !boxes.has(target)) continue;
    const boundary = boundaryBoxes.get(flow.id);
    const origin = boundary ?? (boxes.get(source) as Box);
    const destination = boxes.get(target) as Box;
    const points = route(toBox(origin), toBox(destination), flow.kind === "failure" ? "sequence" : flow.kind, {
      sourceGateway: GATEWAY_TYPES.includes(types.get(source) as PlainType),
      targetGateway: GATEWAY_TYPES.includes(types.get(target) as PlainType),
      sourceBoundary: boundary !== undefined,
      boundarySide: boundarySides.get(flow.id) ?? "bottom",
    });
    routed.push({
      id: flow.id, source, target, points: points.map((p): [number, number] => [p.x, p.y]), origin, destination,
      originKey: boundary ? `boundary:${flow.id}` : source, destinationKey: target,
      originOutline: boundary ? "circle" : outlineOf(types.get(source)), destinationOutline: outlineOf(types.get(target)),
      fixed: flow.kind === "association",
    });
  }
  const separated = separate(routed, content.connection_routing ?? "merge");
  const flowOf = new Map(flows.map((f) => [f.id, f]));
  const outFlows: LayoutOut["flows"] = routed.map((c) => {
    const flow = flowOf.get(c.id) as LayoutContentIn["flows"][number];
    return { id: c.id, kind: flow.kind, source: c.source, target: c.target, label: flow.label, points: separated.get(c.id) as [number, number][] };
  });

  const extentX = Math.max(0, ...outPools.map((p) => p.x + p.width), ...[...boxes.values()].map((b) => b[0] + b[2]));
  const extentY = Math.max(0, ...outPools.map((p) => p.y + p.height), ...[...boxes.values()].map((b) => b[1] + b[3]));
  return { width: extentX, height: extentY, pools: outPools, lanes: outLanes, steps: outSteps, boundaries: outBoundaries, flows: outFlows };
}

/**
 * The input of `layout` for the steps of one parent of a resolved content: its pools, lanes, the steps drawn as their BPMN
 * type, its explicit and implied connections and the automatic start and end events of each process.
 *
 * @param content A resolved content (`resolveContent`).
 * @param parent The step whose children to draw; `null` for the top level.
 * @param words `{lane id: words}` to write on each pool and lane instead of its name.
 */
export function bpmnContent(content: WorkflowContent, words: ReadonlyMap<string, string> = new Map(), parent: string | null = null): LayoutContentIn {
  const nested = parent !== null;
  const poolsOut = nested ? [] : content.lanes.filter((l) => l.kind === "pool").map((l) => ({ id: l.id, name: words.get(l.id) ?? l.name }));
  const lanesOut = nested ? [] : content.lanes.filter((l) => l.kind === "lane")
    .map((l) => ({ id: l.id, name: words.get(l.id) ?? l.name, pool_id: l.pool_id }));
  const level = content.steps.filter((s) => s.parent_step_id === parent);
  const byPool = new Map<string | null, typeof level>();
  for (const step of level) {
    const key = nested ? null : step.effective_pool_id;
    byPool.set(key, [...(byPool.get(key) ?? []), step]);
  }
  const laneOf = (step: (typeof level)[number] | undefined) => (step && step.effective_lane_id && !nested ? step.effective_lane_id : null);
  const flows: LayoutContentIn["flows"] = [];
  const stepsOut: LayoutStepIn[] = [];
  const places = content.drawing_places ?? {};
  const automaticEntry = (kind: "start" | "end", pool: string | null, type: DrawnType, lane: string | null): LayoutStepIn => {
    const id = autoKey(kind, parent, pool);
    const place = places[id] as { x?: number; y?: number } | undefined;
    return { id, name: "", type, pool_id: pool, lane_id: lane, x: place?.x ?? null, y: place?.y ?? null };
  };
  for (const [pool, group] of byPool) {
    const taking = group.filter((s) => !NOT_IN_THE_FLOW.includes(s.step_type));
    const first = taking[0];
    const last = taking[taking.length - 1];
    for (const step of group) {
      if (step === first && step.event_look !== "start") {
        const begin = automaticEntry("start", pool, "start_event", laneOf(first));
        stepsOut.push(begin);
        flows.push({ id: `${begin.id}-flow`, source: begin.id, target: step.id, kind: "sequence", label: "" });
      }
      stepsOut.push({
        id: step.id, name: step.name, type: derivedType(step.step_type, step.call !== null, step.has_children, step.event_look),
        ...(step.trigger === "none" ? {} : { trigger: step.trigger }),
        pool_id: nested || !step.effective_pool_id ? null : step.effective_pool_id, lane_id: laneOf(step),
        x: step.bpmn_x, y: step.bpmn_y,
      });
      if (step === last && step.event_look !== "end") {
        const finish = automaticEntry("end", pool, "end_event", laneOf(step));
        stepsOut.push(finish);
        flows.push({ id: `${finish.id}-flow`, source: step.id, target: finish.id, kind: "sequence", label: "" });
      }
    }
  }
  const drawn = new Set(stepsOut.map((s) => s.id));
  for (const flow of content.flows) {
    if (drawn.has(flow.source_step_id) && drawn.has(flow.target_step_id)) {
      const place = (flow.flow_kind === "failure" ? places[boundaryKey(flow.source_step_id, flow.target_step_id)] : undefined) as
        BoundaryPlace | undefined;
      flows.push({
        id: flow.id, source: flow.source_step_id, target: flow.target_step_id, kind: flow.flow_kind, label: flow.label,
        ...(place ? { boundary: { side: place.side, offset: place.offset } } : {}),
      });
    }
  }
  for (const implied of content.implied_flows) {
    if (drawn.has(implied.source_step_id) && drawn.has(implied.target_step_id)) {
      flows.push({
        id: `implied-${implied.source_step_id}-${implied.target_step_id}`, source: implied.source_step_id,
        target: implied.target_step_id, kind: implied.flow_kind, label: "",
      });
    }
  }
  return {
    pools: poolsOut, lanes: lanesOut, steps: stepsOut, flows, connection_routing: content.connection_routing,
    boundary_position: content.boundary_position, boundary_symbol: content.boundary_symbol,
  };
}
