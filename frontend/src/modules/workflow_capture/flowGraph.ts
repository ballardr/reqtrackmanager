/**
 * Module: modules/workflow_capture/flowGraph
 *
 * Lays a workflow's connections out as a branch graph beside the rows of its outline: which lane each connection runs in
 * and which part of it each row draws.
 *
 * Responsibilities:
 * - `visibleAnchors`: for every step, the visible row it is drawn against (the step itself, or its nearest visible
 *   ancestor when a folded parent hides it).
 * - `flowEdges`: the connections of a content, explicit and implied.
 * - `routeThroughSubSteps`: for a parent shown expanded, redraw the connections of the whole step through its sub-steps.
 * - `layoutFlowGraph`: from the visible rows in order and the connections between them, give each connection a lane and
 *   each row the piece of every connection that passes through it.
 *
 * Design decisions:
 * - A pure function of ids and connections, so the lane rules are tested from a table of cases (`flowGraph.stories`)
 *   and the drawing has no measurement of its own: each row draws only its own pieces, so a row of any height stays whole.
 * - Lane 0 is the main sequence, one straight line joining each row to the next. A connection joining neighbouring rows
 *   takes it, the strongest kind first (sequence, message, failure, association) when several join the same pair.
 * - Every other connection runs in a lane of its own to the side: it leaves its first row, runs down its lane and rejoins
 *   at its last row. A connection reaching forward takes the lowest lane free over its rows, the shortest first; a loop
 *   (a connection to an earlier row) takes a lane outside every forward connection it spans, so it returns on the outer
 *   side.
 * - Two connections touching the same row never share a lane, because the end of one and the start of another in one
 *   lane would read as a single line.
 * - Lanes past the cap are not drawn; each row an unseen connection starts or ends on counts it, so the mark can name how
 *   many are hidden.
 * - An expanded parent's connections are drawn through its sub-steps, never invented: a line enters from the parent's
 *   row to each sub-step with no incoming connection inside the parent, and the parent's connection to a step outside
 *   leaves from each sub-step with no outgoing connection inside it, whatever its kind. These lines are marked `through`
 *   and keep the parent as `sourceId`, so a click opens the parent's connections. Nothing stored changes; a parent whose
 *   sub-steps all lead on inside it (no exit) keeps its direct line so no connection is lost from the drawing.
 * - A connection whose two ends are the same visible row (both inside a folded parent) is internal and is not drawn; one
 *   joining a hidden step is drawn against its visible ancestor, and duplicates after that are drawn once.
 *
 * Dependencies: this module's types.
 */
import type { Flow, FlowKind, Step, WorkflowContent } from "./types";

/** The most lanes drawn beside the main sequence; more are counted, not drawn. */
export const MAX_FLOW_LANES = 4;

/** Kinds strongest first: the one that takes the main sequence when several join the same pair of rows. */
const KIND_STRENGTH: readonly FlowKind[] = ["sequence", "message", "failure", "association"];

/** One connection between two steps, before it is placed. */
export interface FlowEdge {
  /** Unique across the workflow. */
  key: string;
  sourceId: string;
  targetId: string;
  kind: FlowKind;
  /** The stored connection, or `null` for one the order of the steps implies. */
  flow: Flow | null;
  /** The step the line is drawn from when it is not `sourceId`: the sub-step an expanded parent's connection leaves from. */
  drawnFrom?: string;
  /** Whether it is the drawing of a parent's connection through its sub-steps, not a connection of its own. */
  through?: boolean;
}

/** A connection once it has a lane. */
export interface PlacedEdge extends FlowEdge {
  /** The visible rows it joins, by index in the rows' order. */
  from: number;
  to: number;
  /** 0 for the main sequence, 1 and up for a branch. */
  lane: number;
  /** Whether it returns to an earlier row. */
  loop: boolean;
  /** Whether it is drawn (a lane past the cap is not). */
  drawn: boolean;
  /** The connections this one stands for when several were merged against one pair of rows. */
  keys: string[];
}

/** The part of a branch one row draws. */
export type BranchPart = "start" | "through" | "end";

/** What one row draws of one branch. */
export interface BranchPiece {
  edge: PlacedEdge;
  lane: number;
  part: BranchPart;
  /** Whether the arrowhead is in this row: the row the connection arrives at. */
  arrow: boolean;
}

/** What one row draws. */
export interface RowGraph {
  /** The main-sequence connection arriving from the row above, and the one leaving to the row below. */
  up: PlacedEdge | null;
  down: PlacedEdge | null;
  branches: BranchPiece[];
  /** Connections that start or end on this row and are not drawn for want of a lane. */
  hidden: number;
}

export interface FlowGraph {
  /** Per visible row id. */
  rows: Map<string, RowGraph>;
  edges: PlacedEdge[];
  /** The lanes drawn including the main sequence (always at least 1). */
  laneCount: number;
  /** Connections not drawn for want of a lane. */
  hidden: number;
}

/**
 * @param steps Every step of the workflow (a hidden step is mapped to its visible ancestor).
 * @param visible The ids of the rows shown.
 * @returns For each step id, the id of the visible row it is drawn against; a step with none is left out.
 */
export function visibleAnchors(steps: readonly Pick<Step, "id" | "parent_step_id">[], visible: ReadonlySet<string>): Map<string, string> {
  const byId = new Map(steps.map((s) => [s.id, s]));
  const anchors = new Map<string, string>();
  for (const step of steps) {
    let current: string | null = step.id;
    const seen = new Set<string>();
    while (current !== null && !visible.has(current) && !seen.has(current)) {
      seen.add(current);
      current = byId.get(current)?.parent_step_id ?? null;
    }
    if (current !== null && visible.has(current)) anchors.set(step.id, current);
  }
  return anchors;
}

/**
 * @param content The workflow's content with its implied connections.
 * @returns Every connection, explicit then implied, keyed as `connectionsOf` keys them.
 */
export function flowEdges(content: Pick<WorkflowContent, "flows" | "implied_flows">): FlowEdge[] {
  return [
    ...content.flows.map((f) => ({ key: f.id, sourceId: f.source_step_id, targetId: f.target_step_id, kind: f.flow_kind, flow: f })),
    ...content.implied_flows.map((f) => ({
      key: `${f.source_step_id}:${f.target_step_id}`, sourceId: f.source_step_id, targetId: f.target_step_id, kind: f.flow_kind, flow: null,
    })),
  ];
}

const strength = (kind: FlowKind) => KIND_STRENGTH.indexOf(kind);

/** How much an edge is a connection of its own: stored over implied over drawn through sub-steps. */
const realness = (edge: Pick<FlowEdge, "flow" | "through">) => (edge.through ? 0 : edge.flow ? 2 : 1);

/**
 * Draws the connections of every expanded parent through its sub-steps (see the module notes).
 *
 * @param edges Every connection of the workflow (`flowEdges`).
 * @param steps Every step of the workflow, in outline order.
 * @param visible The ids of the rows shown; a parent with a shown sub-step is expanded.
 * @returns The connections to lay out: those that do not leave an expanded parent unchanged, those that do replaced by
 *   one line per exit sub-step, and one entry line from each expanded parent to each of its entry sub-steps.
 */
export function routeThroughSubSteps(
  edges: readonly FlowEdge[], steps: readonly Pick<Step, "id" | "parent_step_id">[], visible: ReadonlySet<string>,
): FlowEdge[] {
  const parentOf = new Map(steps.map((s) => [s.id, s.parent_step_id]));
  // The step and every ancestor of it, so "inside a parent" is one lookup.
  const lineage = new Map<string, Set<string>>();
  for (const { id } of steps) {
    const chain = new Set<string>([id]);
    for (let up = parentOf.get(id) ?? null; up !== null && !chain.has(up); up = parentOf.get(up) ?? null) chain.add(up);
    lineage.set(id, chain);
  }
  const within = (id: string, root: string) => lineage.get(id)?.has(root) ?? false;
  /** Whether `id` is in the parent's subtree and is not the parent. */
  const under = (id: string, parent: string) => id !== parent && within(id, parent);

  const entries = new Map<string, string[]>();
  const exits = new Map<string, string[]>();
  for (const { id: parent } of steps) {
    const kids = steps.filter((s) => s.parent_step_id === parent && visible.has(s.id)).map((s) => s.id);
    if (kids.length === 0) continue;
    const joinsInside = (kid: string, own: (e: FlowEdge) => string, other: (e: FlowEdge) => string) =>
      edges.some((e) => within(own(e), kid) && under(other(e), parent) && !within(other(e), kid));
    entries.set(parent, kids.filter((k) => !joinsInside(k, (e) => e.targetId, (e) => e.sourceId)));
    const leaving = kids.filter((k) => !joinsInside(k, (e) => e.sourceId, (e) => e.targetId));
    if (leaving.length > 0) exits.set(parent, leaving);
  }

  /** The steps a connection from `source` to `target` leaves from: `source`, or the exits of an expanded parent, down to the innermost. */
  const startsOf = (source: string, target: string, seen: ReadonlySet<string> = new Set()): string[] => {
    const leaving = exits.get(source);
    if (!leaving || seen.has(source) || within(target, source)) return [source];
    return leaving.flatMap((k) => startsOf(k, target, new Set([...seen, source])));
  };

  const routed = edges.flatMap((edge): FlowEdge[] => {
    const starts = startsOf(edge.sourceId, edge.targetId);
    if (starts.length === 1 && starts[0] === edge.sourceId) return [edge];
    return starts.map((start) => ({ ...edge, key: `${edge.key}@${start}`, drawnFrom: start, through: true }));
  });
  for (const [parent, first] of entries) {
    for (const kid of first) routed.push({ key: `${parent}>${kid}:enter`, sourceId: parent, targetId: kid, kind: "sequence", flow: null, through: true });
  }
  return routed;
}

/**
 * @param order The ids of the visible rows, top to bottom.
 * @param edges Every connection of the workflow, explicit and implied.
 * @param anchors Each step id's visible row (`visibleAnchors`); a step with none is not drawn.
 * @param cap The most lanes drawn beside the main sequence.
 * @returns The lane of every connection and what each row draws.
 */
export function layoutFlowGraph(
  order: readonly string[], edges: readonly FlowEdge[], anchors: ReadonlyMap<string, string>, cap = MAX_FLOW_LANES,
): FlowGraph {
  const index = new Map(order.map((id, i) => [id, i]));
  // Draw each connection against its visible rows; one joining a row to itself is internal, and twins merge.
  const merged = new Map<string, PlacedEdge>();
  for (const edge of edges) {
    const from = index.get(anchors.get(edge.drawnFrom ?? edge.sourceId) ?? "");
    const to = index.get(anchors.get(edge.targetId) ?? "");
    if (from === undefined || to === undefined || from === to) continue;
    const id = `${from}>${to}:${edge.kind}`;
    const twin = merged.get(id);
    if (twin) {
      twin.keys.push(edge.key);
      // A connection of its own stands for a twin drawn through sub-steps, and a stored one for its implied twin, so the
      // one that opens an editor is the most real.
      if (realness(edge) > realness(twin)) Object.assign(twin, { key: edge.key, flow: edge.flow, sourceId: edge.sourceId, through: edge.through });
      continue;
    }
    merged.set(id, { ...edge, from, to, lane: -1, loop: to < from, drawn: true, keys: [edge.key] });
  }
  const placed = [...merged.values()];

  // The main sequence: one connection per pair of neighbouring rows, the strongest kind.
  const mainOf = new Map<number, PlacedEdge>();
  for (const edge of placed) {
    if (edge.to !== edge.from + 1) continue;
    const current = mainOf.get(edge.from);
    if (!current || strength(edge.kind) < strength(current.kind)) mainOf.set(edge.from, edge);
  }
  for (const edge of mainOf.values()) edge.lane = 0;

  // Branches: forward first (shortest, then highest, first), then loops outside the forward ones they span.
  const spans = (edge: PlacedEdge) => [Math.min(edge.from, edge.to), Math.max(edge.from, edge.to)] as const;
  const overlaps = (a: PlacedEdge, b: PlacedEdge) => {
    const [aTop, aBottom] = spans(a);
    const [bTop, bBottom] = spans(b);
    return aTop <= bBottom && bTop <= aBottom;
  };
  const branches = placed.filter((edge) => edge.lane !== 0);
  const forward = branches.filter((e) => !e.loop).sort((a, b) => (a.to - a.from) - (b.to - b.from) || a.from - b.from || strength(a.kind) - strength(b.kind));
  const loops = branches.filter((e) => e.loop).sort((a, b) => (a.from - a.to) - (b.from - b.to) || a.to - b.to || strength(a.kind) - strength(b.kind));
  const lanes: PlacedEdge[] = [];
  const free = (edge: PlacedEdge, lane: number) => !lanes.some((other) => other.lane === lane && overlaps(edge, other));
  for (const edge of forward) {
    let lane = 1;
    while (!free(edge, lane)) lane += 1;
    edge.lane = lane;
    lanes.push(edge);
  }
  for (const edge of loops) {
    let lane = 1 + Math.max(0, ...lanes.filter((other) => !other.loop && overlaps(edge, other)).map((other) => other.lane));
    while (!free(edge, lane)) lane += 1;
    edge.lane = lane;
    lanes.push(edge);
  }

  const rows = new Map<string, RowGraph>(order.map((id) => [id, { up: null, down: null, branches: [], hidden: 0 }]));
  const rowAt = (i: number) => rows.get(order[i]) as RowGraph;
  let hidden = 0;
  let deepest = 0;
  const sorted = placed.sort((a, b) => a.from - b.from || a.to - b.to || strength(a.kind) - strength(b.kind));
  for (const edge of sorted) {
    if (edge.lane === 0) {
      rowAt(edge.from).down = edge;
      rowAt(edge.to).up = edge;
      continue;
    }
    if (edge.lane > cap) {
      edge.drawn = false;
      hidden += 1;
      rowAt(edge.from).hidden += 1;
      rowAt(edge.to).hidden += 1;
      continue;
    }
    deepest = Math.max(deepest, edge.lane);
    const [top, bottom] = spans(edge);
    const arrivesAt = edge.loop ? top : bottom;
    for (let i = top; i <= bottom; i += 1) {
      rowAt(i).branches.push({
        edge, lane: edge.lane, part: i === top ? "start" : i === bottom ? "end" : "through",
        arrow: i === arrivesAt && edge.kind !== "association",
      });
    }
  }
  return { rows, edges: sorted, laneCount: deepest + 1, hidden };
}
