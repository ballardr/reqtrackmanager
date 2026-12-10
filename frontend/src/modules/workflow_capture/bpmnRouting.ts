/**
 * Module: modules/workflow_capture/bpmnRouting
 *
 * The path of a connection between two shapes of a BPMN drawing, as the list of its waypoints.
 *
 * Responsibilities: `route` (right-angled paths for sequence and message flows, a straight line for an association) and
 * `sideTowards` (where a line with its own vertices meets a shape).
 *
 * Design decisions:
 * - A sequence flow leaves and arrives on the left and right where the target is ahead, above and below where it is in
 *   another row, and runs beneath both shapes where it goes back. A gateway turns at its point.
 * - A flow from a boundary event leaves outward from the edge of its activity the event sits on (downwards from the
 *   bottom edge) and turns into the side of a target beyond it. A side other than the bottom is routed as the bottom after
 *   the picture is turned so that side faces down, and the path is turned back.
 * - A message flow runs top to bottom, since pools are stacked; at a pool's end it meets the pool in line with the other
 *   end.
 * - Coordinates are whole numbers, rounded half up.
 * - No obstacle avoidance: a person adjusts a path that crosses a shape.
 *
 * The server routes the same way (`backend/app/modules/workflow_capture/bpmn_routing.py`); `bpmnDrawingCases.json` holds
 * the cases both are tested against.
 */
export interface Point {
  x: number;
  y: number;
}

export interface Box {
  x: number;
  y: number;
  width: number;
  height: number;
}

/** The clear distance ahead a target needs for a sequence flow to run straight on to it. */
const GAP = 20;
/** How far below both shapes a connection that goes back runs. */
const UNDER = 30;

const whole = (value: number): number => Math.floor(value + 0.5);

/** Rounded points without immediate repeats. */
function points(...pairs: [number, number][]): Point[] {
  const found: Point[] = [];
  for (const [x, y] of pairs) {
    const point = { x: whole(x), y: whole(y) };
    const last = found[found.length - 1];
    if (!last || last.x !== point.x || last.y !== point.y) found.push(point);
  }
  return found;
}

const middleOf = (box: Box): Point => ({ x: box.x + box.width / 2, y: box.y + box.height / 2 });

/** A straight line between the middles of the sides that face each other. */
export function facingPoints(a: Box, b: Box): Point[] {
  const from = middleOf(a);
  const to = middleOf(b);
  if (Math.abs(to.x - from.x) >= Math.abs(to.y - from.y)) {
    const right = to.x >= from.x;
    return points([right ? a.x + a.width : a.x, from.y], [right ? b.x : b.x + b.width, to.y]);
  }
  const down = to.y >= from.y;
  return points([from.x, down ? a.y + a.height : a.y], [to.x, down ? b.y : b.y + b.height]);
}

/** The middle of the side of a box that faces a point. */
export function sideTowards(box: Box, towards: Point): Point {
  const { x: cx, y: cy } = middleOf(box);
  if (Math.abs(towards.x - cx) >= Math.abs(towards.y - cy)) {
    return { x: whole(towards.x >= cx ? box.x + box.width : box.x), y: whole(cy) };
  }
  return { x: whole(cx), y: whole(towards.y >= cy ? box.y + box.height : box.y) };
}

/** The edge of an activity a boundary event sits on. */
export type BoundarySide = "top" | "right" | "bottom" | "left";

type Turn = (x: number, y: number) => [number, number];

/** For each edge but the bottom, the turn of the picture that puts the edge at the bottom and the turn back. */
const TURNS: Record<Exclude<BoundarySide, "bottom">, [Turn, Turn]> = {
  top: [(x, y) => [x, -y], (x, y) => [x, -y]],
  right: [(x, y) => [y, x], (x, y) => [y, x]],
  left: [(x, y) => [y, -x], (x, y) => [-y, x]],
};

/** A box after a turn of the picture. */
function turnedBox(box: Box, turn: Turn): Box {
  const [x0, y0] = turn(box.x, box.y);
  const [x1, y1] = turn(box.x + box.width, box.y + box.height);
  return { x: Math.min(x0, x1), y: Math.min(y0, y1), width: Math.abs(x1 - x0), height: Math.abs(y1 - y0) };
}

export interface RouteEnds {
  sourceBoundary?: boolean;
  /** The edge of its activity the boundary event sits on; the bottom when omitted. */
  boundarySide?: BoundarySide;
  sourceGateway?: boolean;
  targetGateway?: boolean;
  sourcePool?: boolean;
  targetPool?: boolean;
}

/** The waypoints of a connection of a kind from the shape `a` to the shape `b`. */
export function route(a: Box, b: Box, kind: string, ends: RouteEnds = {}): Point[] {
  if (kind === "association") return facingPoints(a, b);
  const side = ends.boundarySide ?? "bottom";
  if (ends.sourceBoundary && side !== "bottom") {
    const [forward, back] = TURNS[side];
    const turned = route(turnedBox(a, forward), turnedBox(b, forward), kind, { sourceBoundary: true });
    return points(...turned.map(({ x, y }) => back(x, y)));
  }
  const { x: ax, y: ay } = middleOf(a);
  const { x: bx, y: by } = middleOf(b);
  const aRight = a.x + a.width;
  const aBottom = a.y + a.height;
  const bBottom = b.y + b.height;
  if (a.x === b.x && a.y === b.y && a.width === b.width && a.height === b.height) {
    return points([aRight, ay], [aRight + GAP, ay], [aRight + GAP, a.y - GAP], [ax, a.y - GAP], [ax, a.y]);
  }
  if (kind === "message") {
    const x1 = ends.sourcePool ? bx : ax;
    const x2 = ends.targetPool ? ax : bx;
    const run = (start: number, end: number) => {
      if (whole(x1) === whole(x2)) return points([x1, start], [x2, end]);
      const middle = (start + end) / 2;
      return points([x1, start], [x1, middle], [x2, middle], [x2, end]);
    };
    if (b.y >= aBottom) return run(aBottom, b.y);
    if (a.y >= bBottom) return run(a.y, bBottom);
    return facingPoints(a, b);
  }
  if (ends.sourceBoundary) {
    if (b.y >= aBottom + GAP) {
      if (b.x >= ax + GAP) return points([ax, aBottom], [ax, by], [b.x, by]);
      if (ax - GAP >= b.x + b.width) return points([ax, aBottom], [ax, by], [b.x + b.width, by]);
      const middle = (aBottom + b.y) / 2;
      return points([ax, aBottom], [ax, middle], [bx, middle], [bx, b.y]);
    }
    const beneath = Math.max(aBottom, bBottom) + UNDER;
    return points([ax, aBottom], [ax, beneath], [bx, beneath], [bx, bBottom]);
  }
  if (b.x >= aRight + GAP) {
    if (whole(ay) === whole(by)) return points([aRight, ay], [b.x, by]);
    if (ends.sourceGateway) return points([ax, by > ay ? aBottom : a.y], [ax, by], [b.x, by]);
    if (ends.targetGateway) return points([aRight, ay], [bx, ay], [bx, by > ay ? b.y : bBottom]);
    const middle = (aRight + b.x) / 2;
    return points([aRight, ay], [middle, ay], [middle, by], [b.x, by]);
  }
  if (b.y >= aBottom + GAP || a.y >= bBottom + GAP) {
    const down = b.y > a.y;
    const start = down ? aBottom : a.y;
    const end = down ? b.y : bBottom;
    if (whole(ax) === whole(bx)) return points([ax, start], [bx, end]);
    const middle = (start + end) / 2;
    return points([ax, start], [ax, middle], [bx, middle], [bx, end]);
  }
  const under = Math.max(aBottom, bBottom) + UNDER;
  return points([ax, aBottom], [ax, under], [bx, under], [bx, bBottom]);
}
