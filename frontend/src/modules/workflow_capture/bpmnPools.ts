/**
 * Module: modules/workflow_capture/bpmnPools
 *
 * Every change a person can make to the pools and lanes of the editor's model.
 *
 * Responsibilities: `addPool`, `addLane`, `renameContainer`, `removeContainer`, `moveLane`, `resizeContainer`,
 * `moveToContainer` and `minimumSize`.
 *
 * Design decisions:
 * - A pool reads from left to right, its name in a band on its left and its lanes stacked beside the band. Room is made
 *   by growing a pool and moving what is drawn below it. Lanes are added to and reordered in such a pool only; a pool
 *   drawn from top to bottom by another tool is kept and shown as it is.
 * - A pool or lane never shrinks past what is drawn in it.
 * - Removing a lane gives its room and content to the lane beside it. A pool is removed only when it is the only one,
 *   whose content then stays, or when nothing is in it.
 * - Moving a step to another pool turns its sequence connections into message connections and the reverse, keeping their
 *   ids; where the notation allows neither the move is refused.
 * - The same rules apply on the server (`backend/app/modules/workflow_capture/bpmn_lanes.py`) to changes made from the
 *   outline.
 *
 * Dependencies: `bpmnModel`.
 */
import {
  MAX_CONTAINERS, PADDING, POOL_BAND, centreOf, contentArea, endType, hasPools, holds, linkProblem, newElementId, poolOf,
  roomIn, samePool, settle, widenToFit, type BpmnContainer, type BpmnEdge, type BpmnModel, type Box,
} from "./bpmnModel";

export const LANE_HEIGHT = 150;
export const POOL_SIZE = { width: 600, height: 200 };
const POOL_GAP = 40;
const WRAP_PADDING = 40;
const FIRST_POOL = { x: 130, y: 80 };
/** The least a pool or lane is drawn at. */
const LEAST = { width: 200, height: 60 };

export interface Changed {
  model: BpmnModel;
  problem: string | null;
}

const bottomOf = (box: Box) => box.y + box.height;

/** The lanes directly in a pool or lane, from the top. */
export function lanesIn(model: BpmnModel, parent: string): BpmnContainer[] {
  return model.containers.filter((c) => c.kind === "lane" && c.parent === parent).sort((a, b) => a.y - b.y || a.x - b.x);
}

/** A lane with every lane inside it. */
function withDescendants(model: BpmnModel, id: string): Set<string> {
  const found = new Set([id]);
  for (let grew = true; grew;) {
    grew = false;
    for (const c of model.containers) {
      if (c.parent && found.has(c.parent) && !found.has(c.id)) {
        found.add(c.id);
        grew = true;
      }
    }
  }
  return found;
}

/** Each pool followed by its lanes, lanes from the top, then the lanes of a diagram without pools. */
export function orderContainers(containers: readonly BpmnContainer[]): BpmnContainer[] {
  const out: BpmnContainer[] = [];
  const walk = (parent: string | null, pool: string | null) => {
    const lanes = containers
      .filter((c) => c.kind === "lane" && c.parent === parent && c.pool === pool)
      .sort((a, b) => a.y - b.y || a.x - b.x);
    for (const lane of lanes) {
      out.push(lane);
      walk(lane.id, pool);
    }
  };
  for (const pool of containers.filter((c) => c.kind === "pool")) {
    out.push(pool);
    walk(pool.id, pool.id);
  }
  walk(null, null);
  return [...out, ...containers.filter((c) => !out.includes(c))];
}

/** Moves everything drawn at or under `from` down by `by` (up when negative), apart from the ids given. */
function shiftBelow(model: BpmnModel, from: number, by: number, except: ReadonlySet<string> = new Set()): BpmnModel {
  const move = <T extends Box & { id: string }>(item: T): T => (!except.has(item.id) && item.y >= from ? { ...item, y: item.y + by } : item);
  return { ...model, containers: model.containers.map(move), nodes: model.nodes.map(move), others: model.others.map(move) };
}

/** The box around several. */
const boundingBox = (items: readonly Box[]): Box => {
  const left = Math.min(...items.map((b) => b.x));
  const top = Math.min(...items.map((b) => b.y));
  return { x: left, y: top, width: Math.max(...items.map((b) => b.x + b.width)) - left, height: Math.max(...items.map(bottomOf)) - top };
};

/** Adds a pool. The first one takes in everything already drawn; a later one goes below the others, empty. */
export function addPool(model: BpmnModel, name: string): Changed & { id: string | null } {
  if (model.containers.length >= MAX_CONTAINERS) {
    return { model, id: null, problem: `A diagram holds at most ${MAX_CONTAINERS} pools and lanes.` };
  }
  const id = newElementId("Participant");
  const pools = model.containers.filter((c) => c.kind === "pool");
  let box: Box;
  if (pools.length === 0) {
    const drawn: Box[] = [...model.nodes, ...model.others, ...model.containers];
    if (drawn.length === 0) {
      box = { ...FIRST_POOL, ...POOL_SIZE };
    } else {
      const around = boundingBox(drawn);
      box = {
        x: around.x - POOL_BAND - WRAP_PADDING, y: around.y - WRAP_PADDING,
        width: Math.max(POOL_SIZE.width, around.width + POOL_BAND + 2 * WRAP_PADDING),
        height: Math.max(POOL_SIZE.height, around.height + 2 * WRAP_PADDING),
      };
    }
  } else {
    box = {
      x: Math.min(...pools.map((p) => p.x)), y: Math.max(...pools.map(bottomOf)) + POOL_GAP,
      width: Math.max(...pools.map((p) => p.width)), height: POOL_SIZE.height,
    };
  }
  const pool: BpmnContainer = { id, kind: "pool", name, parent: null, pool: id, horizontal: true, ...box };
  let next: BpmnModel = { ...model, containers: [...model.containers, pool] };
  if (pools.length === 0) {
    next = {
      ...next,
      containers: next.containers.map((c) => (c.kind === "lane" ? { ...c, pool: id, parent: c.parent ?? id } : c)),
      nodes: next.nodes.map((n) => ({ ...n, container: n.container ?? id })),
      others: next.others.map((o) => ({ ...o, container: id })),
    };
  }
  return { model: { ...next, containers: orderContainers(next.containers) }, id, problem: null };
}

/** Adds a lane at the foot of a pool. A pool's first lane takes in the pool's steps. */
export function addLane(model: BpmnModel, poolId: string, name: string): Changed & { id: string | null } {
  const pool = model.containers.find((c) => c.id === poolId && c.kind === "pool");
  if (!pool || !pool.horizontal) return { model, id: null, problem: "A lane is added to a pool that reads from left to right." };
  if (model.containers.length >= MAX_CONTAINERS) {
    return { model, id: null, problem: `A diagram holds at most ${MAX_CONTAINERS} pools and lanes.` };
  }
  const id = newElementId("Lane");
  const common = { id, kind: "lane" as const, name, parent: pool.id, pool: pool.id, horizontal: true };
  const beside = { x: pool.x + POOL_BAND, width: pool.width - POOL_BAND };
  let next: BpmnModel;
  if (lanesIn(model, pool.id).length === 0) {
    next = {
      ...model,
      containers: [...model.containers, { ...common, ...beside, y: pool.y, height: pool.height }],
      // An annotation or data object is placed by where it is drawn; every other element is named by its lane.
      nodes: model.nodes.map((n) => (n.container === pool.id ? { ...n, container: id } : n)),
    };
  } else {
    const foot = bottomOf(pool);
    const shifted = shiftBelow(model, foot, LANE_HEIGHT);
    next = {
      ...shifted,
      containers: [
        ...shifted.containers.map((c) => (c.id === pool.id ? { ...c, height: c.height + LANE_HEIGHT } : c)),
        { ...common, ...beside, y: foot, height: LANE_HEIGHT },
      ],
    };
  }
  return { model: settle(model, { ...next, containers: orderContainers(next.containers) }), id, problem: null };
}

export function renameContainer(model: BpmnModel, id: string, name: string): BpmnModel {
  return { ...model, containers: model.containers.map((c) => (c.id === id ? { ...c, name } : c)) };
}

function removeLane(model: BpmnModel, lane: BpmnContainer): BpmnModel {
  const gone = withDescendants(model, lane.id);
  const siblings = lanesIn(model, lane.parent ?? "").filter((c) => c.pool === lane.pool);
  const at = siblings.findIndex((c) => c.id === lane.id);
  const neighbour = at > 0 ? siblings[at - 1] : siblings[at + 1];
  let containers = model.containers.filter((c) => !gone.has(c.id));
  let heir: string | null = lane.parent;
  if (neighbour) {
    // The neighbour, with the lane at its touching edge at each depth, grows over the room left.
    const chain = new Set([neighbour.id]);
    let deepest = neighbour.id;
    for (;;) {
      const inner = lanesIn(model, deepest);
      if (inner.length === 0) break;
      deepest = inner[at > 0 ? inner.length - 1 : 0].id;
      chain.add(deepest);
    }
    heir = deepest;
    containers = containers.map((c) => (chain.has(c.id)
      ? { ...c, y: at > 0 ? c.y : c.y - lane.height, height: c.height + lane.height }
      : c));
  }
  const nodes = model.nodes.map((n) => (n.container && gone.has(n.container) ? { ...n, container: heir ?? lane.pool } : n));
  return { ...model, containers, nodes };
}

/** @returns The drawing without the pool or lane, or why it stays. */
export function removeContainer(model: BpmnModel, id: string): Changed {
  const found = model.containers.find((c) => c.id === id);
  if (!found) return { model, problem: null };
  if (found.kind === "lane") return { model: removeLane(model, found), problem: null };
  const alone = model.containers.filter((c) => c.kind === "pool").length === 1;
  if (!alone && [...model.nodes, ...model.others].some((n) => poolOf(model, n.id) === id)) {
    return { model, problem: "Move or delete the steps in this pool first." };
  }
  const gone = new Set(alone ? [id] : model.containers.filter((c) => c.pool === id).map((c) => c.id));
  const containers = model.containers.filter((c) => !gone.has(c.id)).map((c) => (
    c.pool === id ? { ...c, pool: null, parent: c.parent === id ? null : c.parent } : c
  ));
  return {
    problem: null,
    model: {
      ...model,
      containers: orderContainers(containers),
      nodes: model.nodes.map((n) => (n.container === id ? { ...n, container: null } : n)),
      others: model.others.map((o) => (o.container === id ? { ...o, container: null } : o)),
      edges: model.edges.filter((e) => !gone.has(e.source) && !gone.has(e.target) && !(alone && e.kind === "message")),
    },
  };
}

/** Moves a lane one place up (`-1`) or down (`1`) among the lanes beside it, with everything drawn in each. */
export function moveLane(model: BpmnModel, id: string, direction: -1 | 1): BpmnModel {
  const lane = model.containers.find((c) => c.id === id && c.kind === "lane");
  if (!lane || !lane.horizontal) return model;
  const siblings = lanesIn(model, lane.parent ?? "").filter((c) => c.pool === lane.pool);
  const at = siblings.findIndex((c) => c.id === id);
  const to = at + direction;
  if (to < 0 || to >= siblings.length) return model;
  const order = [...siblings];
  [order[at], order[to]] = [order[to], order[at]];
  const shifts = new Map<string, number>();
  let top = Math.min(...siblings.map((c) => c.y));
  for (const sibling of order) {
    const by = top - sibling.y;
    for (const inner of withDescendants(model, sibling.id)) shifts.set(inner, by);
    for (const item of [...model.nodes, ...model.others]) {
      if (poolOf(model, item.id) === lane.pool && holds(sibling, centreOf(item))) shifts.set(item.id, by);
    }
    top += sibling.height;
  }
  const move = <T extends Box & { id: string }>(item: T): T => {
    const by = shifts.get(item.id);
    return by ? { ...item, y: item.y + by } : item;
  };
  const next = { ...model, containers: model.containers.map(move), nodes: model.nodes.map(move), others: model.others.map(move) };
  return settle(model, { ...next, containers: orderContainers(next.containers) });
}

/** The things drawn in a pool or lane. */
function contentsOf(model: BpmnModel, container: BpmnContainer): Box[] {
  const area = contentArea(container);
  return [...model.nodes, ...model.others].filter((item) => holds(area, centreOf(item)) && poolOf(model, item.id) === container.pool);
}

/** The smallest a pool or lane can be drawn without cutting off what is in it. */
export function minimumSize(model: BpmnModel, id: string): { width: number; height: number } {
  const found = model.containers.find((c) => c.id === id);
  if (!found) return LEAST;
  const inside = contentsOf(model, found);
  const width = inside.length ? Math.max(...inside.map((b) => b.x + b.width)) - found.x + PADDING : 0;
  const height = inside.length ? Math.max(...inside.map(bottomOf)) - found.y + PADDING : 0;
  // A pool is at least as tall as its lanes can be.
  const lanes = found.kind === "pool" ? lanesIn(model, id).length : 0;
  return {
    width: Math.round(Math.min(found.width, Math.max(LEAST.width, width))),
    height: Math.round(Math.min(found.height, Math.max(LEAST.height * Math.max(1, lanes), height))),
  };
}

/** `box` made large enough that nothing drawn in the pool or lane falls outside it. */
function enclosing(model: BpmnModel, found: BpmnContainer, box: Box): Box {
  const inside = contentsOf(model, found);
  const left = Math.min(box.x, ...inside.map((b) => b.x - (found.kind === "pool" ? POOL_BAND : 0)));
  const top = Math.min(box.y, ...inside.map((b) => b.y));
  const right = Math.max(box.x + box.width, left + LEAST.width, ...inside.map((b) => b.x + b.width));
  const bottom = Math.max(bottomOf(box), top + LEAST.height, ...inside.map(bottomOf));
  return { x: Math.round(left), y: Math.round(top), width: Math.round(right - left), height: Math.round(bottom - top) };
}

/** Moves the left and right edges of a pool and its lanes. */
function resizeAcross(model: BpmnModel, pool: string | null, left: number, right: number): BpmnModel {
  if (!left && !right) return model;
  return {
    ...model,
    containers: model.containers.map((c) => (c.pool === pool ? { ...c, x: c.x + left, width: c.width - left + right } : c)),
  };
}

/** Gives a pool or lane a new place and size, as a person dragged its edges. */
export function resizeContainer(model: BpmnModel, id: string, wanted: Box): BpmnModel {
  const found = model.containers.find((c) => c.id === id);
  if (!found) return model;
  const box = enclosing(model, found, wanted);
  if (!found.horizontal) {
    return settle(model, { ...model, containers: model.containers.map((c) => (c.id === id ? { ...c, ...box } : c)) });
  }
  const left = box.x - found.x;
  const right = box.x + box.width - (found.x + found.width);
  const top = box.y - found.y;
  const bottom = bottomOf(box) - bottomOf(found);
  let next = found.pool ? resizeAcross(model, found.pool, left, right)
    : { ...model, containers: model.containers.map((c) => (c.id === id ? { ...c, x: box.x, width: box.width } : c)) };
  const near = (a: number, b: number) => Math.abs(a - b) <= 1;
  if (found.kind === "pool") {
    // The pool's top and bottom lanes follow its edges.
    next = {
      ...next,
      containers: next.containers.map((c) => {
        if (c.id === id) return { ...c, y: box.y, height: box.height };
        if (c.pool !== id) return c;
        const atTop = near(c.y, found.y) ? top : 0;
        const atBottom = near(bottomOf(c), bottomOf(found)) ? bottom : 0;
        return { ...c, y: c.y + atTop, height: c.height - atTop + atBottom };
      }),
    };
  } else if (top || bottom) {
    // The lane grows, with what holds it; what is drawn beyond the moved edge moves with the edge.
    const grown = new Set([id]);
    for (let parent = found.parent; parent; parent = model.containers.find((c) => c.id === parent)?.parent ?? null) {
      grown.add(parent);
    }
    const apply = <T extends Box & { id: string }>(item: T): T => {
      const { height } = item;
      let { y } = item;
      if (grown.has(item.id)) {
        return { ...item, y: y + top, height: height - top + bottom };
      }
      const inner = model.containers.find((c) => c.id === item.id);
      if (inner && withDescendants(model, id).has(item.id)) {
        const atTop = near(inner.y, found.y) ? top : 0;
        const atBottom = near(bottomOf(inner), bottomOf(found)) ? bottom : 0;
        return { ...item, y: y + atTop, height: height - atTop + atBottom };
      }
      const old = model.containers.find((c) => c.id === item.id) ?? item;
      if (old.y >= bottomOf(found) - 1) y += bottom;
      else if (bottomOf(old) <= found.y + 1) y += top;
      return y === item.y ? item : { ...item, y };
    };
    next = { ...next, containers: next.containers.map(apply), nodes: next.nodes.map(apply), others: next.others.map(apply) };
  }
  return settle(model, next);
}

/** Moves a step into a pool or lane. */
export function moveToContainer(model: BpmnModel, nodeId: string, containerId: string): Changed {
  const node = model.nodes.find((n) => n.id === nodeId);
  const target = model.containers.find((c) => c.id === containerId);
  if (!node || !target || node.container === containerId) return { model, problem: null };
  let next: BpmnModel = { ...model, nodes: model.nodes.map((n) => (n.id === nodeId ? { ...n, container: containerId } : n)) };
  const attached = new Set(model.others.filter((o) => o.attachedTo === nodeId).map((o) => o.id));
  next = { ...next, others: next.others.map((o) => (attached.has(o.id) ? { ...o, container: target.pool } : o)) };
  const edges: BpmnEdge[] = [];
  for (const edge of next.edges) {
    const touches = edge.source === nodeId || edge.target === nodeId || attached.has(edge.source) || attached.has(edge.target);
    if (!touches || edge.kind === "association") {
      edges.push(edge);
      continue;
    }
    const same = !hasPools(next) || samePool(next, edge.source, edge.target);
    if (!same && next.others.some((o) => o.id === edge.source && o.attachedTo !== null)) {
      return { model, problem: "A failure path cannot leave its pool. Remove that connection first." };
    }
    const kind = same ? "sequence" : "message";
    const problem = linkProblem(kind, endType(next, edge.source)!, endType(next, edge.target)!, edge.label, same);
    if (problem && kind !== edge.kind) return { model, problem: `${problem} Remove that connection first.` };
    edges.push({ ...edge, kind });
  }
  next = { ...next, edges };
  const at = roomIn({ ...next, nodes: next.nodes.filter((n) => n.id !== nodeId) }, target, node);
  const by = { x: at.x - node.x, y: at.y - node.y };
  next = {
    ...next,
    nodes: next.nodes.map((n) => (n.id === nodeId ? { ...n, ...at } : n)),
    others: next.others.map((o) => (attached.has(o.id) ? { ...o, x: o.x + by.x, y: o.y + by.y } : o)),
  };
  return { model: widenToFit(settle(model, next), target.pool), problem: null };
}
