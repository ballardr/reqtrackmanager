/**
 * Module: modules/architecture/diagramArrange
 *
 * The automatic placement of a diagram's boxes as a pure function, with no React and no knowledge of either diagram type.
 * - Each containment level is laid out on its own, innermost first: a container is sized to hold its arranged children (plus a
 *   header strip and padding) and then takes part in its own level as one box. A line between boxes of different containers
 *   counts at the level where its two ends are siblings; a line inside one container, or from a container to its own content,
 *   takes no part in any other level.
 * - One level is a layered layout (`@dagrejs/dagre`, run in the browser) per connected group of boxes. Groups, which would
 *   otherwise form one very long row, are packed row by row into a roughly square block.
 * - The result is deterministic: the same boxes, lines and options in the same order give the same frames, so arranging an
 *   arranged diagram changes nothing.
 * Both editors map their layout to `ArrangeNode`s and `ArrangeEdge`s and back (`arrangeBlockDiagram`, `arrangeStateMachine`).
 */
import dagre from "@dagrejs/dagre";

/** The direction a diagram reads in: `LR` runs from left to right, `TB` from the top down. */
export type ArrangeDirection = "LR" | "TB";

/** A box to place. `parentId` names the container it sits in; a parent that is not among the nodes makes the box top level. */
export interface ArrangeNode {
  id: string;
  width: number;
  height: number;
  parentId?: string | null;
  /** The least size a container may take when it has content; the content's fit is used when larger. */
  minWidth?: number;
  minHeight?: number;
}

/** A line between two boxes (which may sit at different depths). */
export interface ArrangeEdge {
  source: string;
  target: string;
}

/** Where a box goes: its top left corner and the size it is drawn at (a container's size is the fit of its content). */
export interface ArrangeFrame {
  x: number;
  y: number;
  width: number;
  height: number;
}

/** The space a container keeps around its content. */
export interface ContainerSpace {
  /** Space on every side. */
  padding: number;
  /** Extra space above the content, for the container's name. */
  header: number;
}

/** Spacing, in canvas units. */
export interface ArrangeOptions {
  direction: ArrangeDirection;
  /** Space between boxes of one rank, across the flow. */
  nodeGap?: number;
  /** Space between ranks, along the flow (wide enough for a line's label). */
  rankGap?: number;
  /** Space between packed groups of connected boxes. */
  groupGap?: number;
  container?: ContainerSpace;
}

const NODE_GAP = 48;
const RANK_GAP = 96;
const GROUP_GAP = 64;
const NO_SPACE: ContainerSpace = { padding: 16, header: 0 };
/** A packed block aims at this width-to-height ratio. */
const PACK_RATIO = 1.6;

/** A laid-out level: each box's frame relative to the level's top left corner, and the level's size. */
interface Level {
  frames: Map<string, ArrangeFrame>;
  width: number;
  height: number;
}

/** The groups of connected boxes among `ids` (an edge joins its ends), each in input order, ordered by their first box. */
function connectedGroups(ids: readonly string[], edges: readonly ArrangeEdge[]): string[][] {
  const parent = new Map(ids.map((id) => [id, id]));
  const root = (id: string): string => {
    let at = id;
    while (parent.get(at) !== at) at = parent.get(at) as string;
    return at;
  };
  for (const e of edges) {
    const a = root(e.source);
    const b = root(e.target);
    if (a !== b) parent.set(b, a);
  }
  const groups = new Map<string, string[]>();
  for (const id of ids) {
    const key = root(id);
    groups.set(key, [...(groups.get(key) ?? []), id]);
  }
  return [...groups.values()];
}

/** Lays out one connected group with dagre; frames are relative to the group's top left corner. */
function layeredGroup(sizes: ReadonlyMap<string, { width: number; height: number }>, ids: readonly string[], edges: readonly ArrangeEdge[], options: ArrangeOptions): Level {
  const graph = new dagre.graphlib.Graph();
  graph.setGraph({
    rankdir: options.direction, nodesep: options.nodeGap ?? NODE_GAP, ranksep: options.rankGap ?? RANK_GAP, marginx: 0, marginy: 0,
  });
  graph.setDefaultEdgeLabel(() => ({}));
  for (const id of ids) graph.setNode(id, { width: sizes.get(id)?.width ?? 0, height: sizes.get(id)?.height ?? 0 });
  for (const e of edges) graph.setEdge(e.source, e.target);
  dagre.layout(graph);
  const frames = new Map<string, ArrangeFrame>();
  let right = 0;
  let bottom = 0;
  let left = Infinity;
  let top = Infinity;
  for (const id of ids) {
    const n = graph.node(id);
    const frame = { x: n.x - n.width / 2, y: n.y - n.height / 2, width: n.width, height: n.height };
    frames.set(id, frame);
    left = Math.min(left, frame.x);
    top = Math.min(top, frame.y);
    right = Math.max(right, frame.x + frame.width);
    bottom = Math.max(bottom, frame.y + frame.height);
  }
  if (ids.length === 0) return { frames, width: 0, height: 0 };
  for (const [id, f] of frames) frames.set(id, { ...f, x: f.x - left, y: f.y - top });
  return { frames, width: right - left, height: bottom - top };
}

/** Packs groups row by row into a block about `PACK_RATIO` wide for its height; the groups keep their order. */
function packGroups(groups: readonly Level[], gap: number): Level {
  const area = groups.reduce((sum, g) => sum + (g.width + gap) * (g.height + gap), 0);
  const widest = groups.reduce((most, g) => Math.max(most, g.width), 0);
  const limit = Math.max(widest, Math.sqrt(area * PACK_RATIO));
  const frames = new Map<string, ArrangeFrame>();
  let x = 0;
  let y = 0;
  let rowHeight = 0;
  let width = 0;
  for (const g of groups) {
    if (x > 0 && x + g.width > limit) {
      x = 0;
      y += rowHeight + gap;
      rowHeight = 0;
    }
    for (const [id, f] of g.frames) frames.set(id, { ...f, x: f.x + x, y: f.y + y });
    x += g.width + gap;
    width = Math.max(width, x - gap);
    rowHeight = Math.max(rowHeight, g.height);
  }
  return { frames, width, height: groups.length === 0 ? 0 : y + rowHeight };
}

/**
 * Arranges the boxes.
 *
 * @param nodes The boxes, in a stable order (the order breaks ties, so a changed order can change the result).
 * @param edges The lines. An end that is not among the nodes is ignored.
 * @param options The direction and spacing.
 * @returns The frame of every node, with the arrangement's top left corner at the origin. A container is sized to its content.
 */
export function arrange(nodes: readonly ArrangeNode[], edges: readonly ArrangeEdge[], options: ArrangeOptions): Map<string, ArrangeFrame> {
  const space = options.container ?? NO_SPACE;
  const known = new Set(nodes.map((n) => n.id));
  // A parent that is unknown, the box itself, or part of a cycle makes the box top level (the server keeps nesting a tree).
  const parentOf = new Map(nodes.map((n) => [n.id, n.parentId && known.has(n.parentId) && n.parentId !== n.id ? n.parentId : null]));
  for (const n of nodes) {
    const seenUp = new Set<string>([n.id]);
    for (let up = parentOf.get(n.id) ?? null; up !== null; up = parentOf.get(up) ?? null) {
      if (seenUp.has(up)) {
        parentOf.set(n.id, null);
        break;
      }
      seenUp.add(up);
    }
  }
  const children = new Map<string | null, string[]>();
  for (const n of nodes) {
    const parent = parentOf.get(n.id) ?? null;
    children.set(parent, [...(children.get(parent) ?? []), n.id]);
  }
  const nodeById = new Map(nodes.map((n) => [n.id, n]));
  const lines = edges.filter((e) => known.has(e.source) && known.has(e.target));

  /** The ancestor of `id` that is a child of `level`, or null when `id` is not inside `level`. */
  const liftTo = (id: string, level: string | null): string | null => {
    let at: string | null = id;
    for (let guard = 0; at !== null && guard <= nodes.length; guard += 1) {
      const up: string | null = parentOf.get(at) ?? null;
      if (up === level) return at;
      at = up;
    }
    return null;
  };

  const sizes = new Map<string, { width: number; height: number }>();
  const inner = new Map<string, Level>();

  /** Lays out the children of `level` (innermost containers first, so their sizes are known). */
  const layLevel = (level: string | null): Level => {
    const ids = children.get(level) ?? [];
    for (const id of ids) {
      if (!children.has(id)) continue;
      const content = layLevel(id);
      inner.set(id, content);
      const node = nodeById.get(id) as ArrangeNode;
      sizes.set(id, {
        width: Math.max(node.minWidth ?? 0, content.width + 2 * space.padding),
        height: Math.max(node.minHeight ?? 0, content.height + 2 * space.padding + space.header),
      });
    }
    for (const id of ids) if (!sizes.has(id)) sizes.set(id, { width: (nodeById.get(id) as ArrangeNode).width, height: (nodeById.get(id) as ArrangeNode).height });
    const lifted = lines.flatMap((e) => {
      const source = liftTo(e.source, level);
      const target = liftTo(e.target, level);
      return source !== null && target !== null && source !== target ? [{ source, target }] : [];
    });
    const seen = new Set<string>();
    const unique = lifted.filter((e) => {
      const key = `${e.source}\u0000${e.target}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
    const groups = connectedGroups(ids, unique).map((group) => {
      const members = new Set(group);
      return layeredGroup(sizes, group, unique.filter((e) => members.has(e.source) && members.has(e.target)), options);
    });
    return packGroups(groups, options.groupGap ?? GROUP_GAP);
  };

  const top = layLevel(null);
  const result = new Map<string, ArrangeFrame>();
  /** Writes absolute frames: a box's frame is its level's frame moved by its container's corner. */
  const place = (levelFrames: Level, origin: { x: number; y: number }): void => {
    for (const [id, f] of levelFrames.frames) {
      const frame = { x: f.x + origin.x, y: f.y + origin.y, width: f.width, height: f.height };
      result.set(id, frame);
      const content = inner.get(id);
      if (!content) continue;
      // The content sits centred in the container's room beneath its header, so a container larger than its fit has even margins.
      const roomX = frame.width - 2 * space.padding - content.width;
      const roomY = frame.height - 2 * space.padding - space.header - content.height;
      place(content, { x: frame.x + space.padding + roomX / 2, y: frame.y + space.padding + space.header + roomY / 2 });
    }
  };
  place(top, { x: 0, y: 0 });
  return result;
}

/**
 * @param frames Frames on the canvas.
 * @returns The centre of the box that holds them all, or null with none.
 */
export function centreOf(frames: readonly ArrangeFrame[]): { x: number; y: number } | null {
  if (frames.length === 0) return null;
  const left = Math.min(...frames.map((f) => f.x));
  const top = Math.min(...frames.map((f) => f.y));
  const right = Math.max(...frames.map((f) => f.x + f.width));
  const bottom = Math.max(...frames.map((f) => f.y + f.height));
  return { x: (left + right) / 2, y: (top + bottom) / 2 };
}
