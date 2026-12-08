/**
 * Module: modules/workflow_capture/bpmnArrange
 *
 * Automatic layout of a BPMN drawing: steps in order from left to right, each in its own lane, pools one under another.
 *
 * Responsibilities: `arrange`.
 *
 * Design decisions:
 * - The order from left to right is a layered layout (`@dagrejs/dagre`) of each pool's connections; the height of a step
 *   is decided by its lane, and steps of one lane in the same column are stacked.
 * - A diagram's lanes are its meaning, so no step changes pool or lane.
 * - A boundary event goes with its activity, a group is left where it is, and every connection is routed again.
 * - Every pool is laid out from left to right, one drawn from top to bottom included.
 *
 * External dependencies: `@dagrejs/dagre` (MIT).
 */
import dagre from "@dagrejs/dagre";

import {
  PADDING, POOL_BAND, containerAt, centreOf, routeFor, type BpmnContainer, type BpmnModel, type Box,
} from "./bpmnModel";
import { lanesIn } from "./bpmnPools";

const COLUMN_GAP = 60;
const ROW_GAP = 40;
const POOL_GAP = 40;
const MIN_BAND = 150;
const MIN_EMPTY_BAND = 80;
const MIN_WIDTH = 600;
const ORIGIN = { x: 130, y: 80 };

interface Item extends Box {
  id: string;
  /** The leaf lane, or pool, it is laid out in. */
  band: string;
}

/** The column and the order within it of each item, from a layered layout of the connections between them. */
function columnsOf(items: Item[], model: BpmnModel): Map<string, { column: number; order: number }> {
  const graph = new dagre.graphlib.Graph();
  graph.setGraph({ rankdir: "LR", nodesep: ROW_GAP, ranksep: COLUMN_GAP });
  graph.setDefaultEdgeLabel(() => ({}));
  const ids = new Set(items.map((i) => i.id));
  for (const item of items) graph.setNode(item.id, { width: item.width, height: item.height });
  const onActivity = new Map(model.others.filter((o) => o.attachedTo).map((o) => [o.id, o.attachedTo!]));
  for (const edge of model.edges) {
    const source = onActivity.get(edge.source) ?? edge.source;
    if (source !== edge.target && ids.has(source) && ids.has(edge.target)) graph.setEdge(source, edge.target);
  }
  dagre.layout(graph);
  // Items whose centres are within a few units of each other share a column.
  const centres = [...new Set(items.map((i) => Math.round(graph.node(i.id).x)))].sort((a, b) => a - b);
  const columns: number[] = [];
  const columnOf = new Map<number, number>();
  for (const x of centres) {
    if (columns.length === 0 || x - columns[columns.length - 1] > COLUMN_GAP / 2) columns.push(x);
    columnOf.set(x, columns.length - 1);
  }
  return new Map(items.map((i) => {
    const at = graph.node(i.id);
    return [i.id, { column: columnOf.get(Math.round(at.x))!, order: at.y }];
  }));
}

/** The lanes with none inside them, from the top; the pool itself when it has no lane. */
function bandsOf(model: BpmnModel, holder: string): string[] {
  const lanes = lanesIn(model, holder);
  return lanes.length === 0 ? [holder] : lanes.flatMap((lane) => bandsOf(model, lane.id));
}

interface Section {
  items: Map<string, Box>;
  bands: Map<string, { y: number; height: number }>;
  width: number;
  height: number;
}

/** Lays out one pool's items (or the whole diagram's) with their left and top at the origin. */
function layOut(items: Item[], bandIds: string[], model: BpmnModel): Section {
  const places = columnsOf(items, model);
  const widths: number[] = [];
  for (const item of items) {
    const { column } = places.get(item.id)!;
    widths[column] = Math.max(widths[column] ?? 0, item.width);
  }
  const lefts: number[] = [];
  let x = 2 * PADDING;
  for (let column = 0; column < widths.length; column += 1) {
    lefts[column] = x;
    x += (widths[column] ?? 0) + COLUMN_GAP;
  }
  const placed = new Map<string, Box>();
  const bands = new Map<string, { y: number; height: number }>();
  let top = 0;
  for (const band of bandIds) {
    const inBand = items.filter((i) => i.band === band);
    const stacks = new Map<number, Item[]>();
    for (const item of inBand) {
      const { column } = places.get(item.id)!;
      stacks.set(column, [...(stacks.get(column) ?? []), item]);
    }
    const heightOf = (stack: Item[]) => stack.reduce((sum, i) => sum + i.height, 0) + ROW_GAP * (stack.length - 1);
    const tallest = Math.max(0, ...[...stacks.values()].map(heightOf));
    const height = inBand.length === 0 ? MIN_EMPTY_BAND : Math.max(MIN_BAND, tallest + 2 * ROW_GAP);
    for (const [column, stack] of stacks) {
      stack.sort((a, b) => places.get(a.id)!.order - places.get(b.id)!.order);
      let y = top + (height - heightOf(stack)) / 2;
      for (const item of stack) {
        placed.set(item.id, {
          x: Math.round(lefts[column] + ((widths[column] ?? 0) - item.width) / 2), y: Math.round(y),
          width: item.width, height: item.height,
        });
        y += item.height + ROW_GAP;
      }
    }
    bands.set(band, { y: top, height });
    top += height;
  }
  return { items: placed, bands, width: x - COLUMN_GAP + 2 * PADDING, height: top };
}

/** @returns The drawing laid out afresh. */
export function arrange(model: BpmnModel): BpmnModel {
  const pools = model.containers.filter((c) => c.kind === "pool");
  const topLanes = model.containers.filter((c) => c.kind === "lane" && c.parent === null).map((c) => c.id);
  const movable = [...model.nodes, ...model.others.filter((o) => !o.attachedTo && o.tag !== "group")];

  /** The groups of bands laid out together: one per pool, or one for a diagram without pools. */
  const groups: { holder: string | null; bandIds: string[] }[] = pools.length > 0
    ? pools.map((p) => ({ holder: p.id, bandIds: bandsOf(model, p.id) }))
    : [{ holder: null, bandIds: [...topLanes.flatMap((id) => bandsOf(model, id)), ""] }];

  const bandFor = (item: (typeof movable)[number], bandIds: string[]): string | null => {
    const held = item.container ?? "";
    if (bandIds.includes(held)) return held;
    const under = containerAt(model, centreOf(item))?.id;
    if (under && bandIds.includes(under)) return under;
    // Held by a pool or a lane with lanes inside it: its first band.
    if (model.containers.some((c) => c.id === held)) {
      return bandsOf(model, held).find((band) => bandIds.includes(band)) ?? null;
    }
    return bandIds.includes("") ? "" : null;
  };

  const sections = groups.map(({ holder, bandIds }) => {
    const items: Item[] = [];
    for (const item of movable) {
      if (holder !== null && model.containers.find((c) => c.id === item.container)?.pool !== holder) continue;
      const band = bandFor(item, bandIds);
      if (band !== null) items.push({ ...item, band });
    }
    // The band of what is in no lane is kept only when something is in it.
    const used = bandIds.filter((band) => band !== "" || items.some((i) => i.band === ""));
    return { holder, section: layOut(items, used, model) };
  });

  const width = Math.max(MIN_WIDTH, ...sections.map((s) => s.section.width));
  const boxes = new Map<string, Box>();
  const containers = new Map<string, Box>();
  let y = ORIGIN.y;
  for (const { holder, section } of sections) {
    const band = holder === null ? 0 : POOL_BAND;
    const height = Math.max(section.height, holder === null ? 0 : MIN_BAND);
    for (const [id, box] of section.items) boxes.set(id, { ...box, x: box.x + ORIGIN.x + band, y: box.y + y });
    if (holder !== null) containers.set(holder, { x: ORIGIN.x, y, width: width + band, height });
    for (const [id, at] of section.bands) {
      if (id === "" || id === holder) continue;
      containers.set(id, { x: ORIGIN.x + band, y: y + at.y, width, height: at.height });
    }
    y += height + POOL_GAP;
  }

  // A lane with lanes inside it covers them, each level indented by the width of a name band.
  const cover = (container: BpmnContainer): Box | undefined => {
    const inner = lanesIn(model, container.id).map(cover).filter((box): box is Box => box !== undefined);
    if (container.kind === "lane" && inner.length > 0) {
      const top = Math.min(...inner.map((b) => b.y));
      const bottom = Math.max(...inner.map((b) => b.y + b.height));
      const own = containers.get(container.id);
      const x = own?.x ?? Math.min(...inner.map((b) => b.x)) - POOL_BAND;
      const right = Math.max(...inner.map((b) => b.x + b.width));
      containers.set(container.id, { x, y: top, width: right - x, height: bottom - top });
    }
    return containers.get(container.id);
  };
  model.containers.filter((c) => c.kind === "pool" || c.parent === null).forEach(cover);

  const moved = <T extends Box & { id: string }>(item: T): T => ({ ...item, ...(boxes.get(item.id) ?? {}) });
  const nodes = model.nodes.map(moved);
  const others = model.others.map((other) => {
    if (!other.attachedTo) return moved(other);
    const before = model.nodes.find((n) => n.id === other.attachedTo);
    const after = nodes.find((n) => n.id === other.attachedTo);
    return before && after ? { ...other, x: other.x + after.x - before.x, y: other.y + after.y - before.y } : other;
  });
  const next: BpmnModel = {
    ...model, nodes, others,
    containers: model.containers.map((c) => ({ ...c, ...(containers.get(c.id) ?? {}), horizontal: true })),
  };
  return { ...next, edges: next.edges.map((edge) => ({ ...edge, points: routeFor(next, edge) })) };
}
