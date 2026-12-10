/**
 * Module: modules/workflow_capture/connectionSeparation
 *
 * Keeps the connections of a drawing apart where they meet a shape and where they run side by side.
 *
 * Responsibilities: `separate` (the paths of a drawing's connections, each given its own place on a shape and its own
 * track) and `lineOverlaps` (the pairs of connections that still share a stretch of line).
 *
 * Design decisions:
 * - Two routings, the workflow's `connection_routing` setting. `merge` lets the connections that leave one side of a shape
 *   share a point and a stretch of line, and likewise those that arrive on one side; `separate` gives each connection its
 *   own point. In both, a side that carries departures and arrivals keeps them apart (departures on one half, arrivals on
 *   the other, by the right-hand rule of travel so that the two ends of a connection between facing sides line up), which
 *   also keeps two connections between one pair of shapes in opposite directions on separate lines.
 * - Points on a side are spread evenly about its middle, `SLOT` apart at most and closer on a short side. On a diamond or
 *   a circle the end is drawn on the outline, so it is pulled in by what the outline leaves out.
 * - A connection with a point of its own keeps the route it had: its first and last stretch move to the point. A straight
 *   connection whose two points differ turns by a 45 degree angle between them, and so does a jog of at most `JOG` made
 *   by a move, leaving at least `MARGIN` of straight line before the arrow head; a longer jog, or one with no room, stays
 *   at right angles.
 * - A connection back along the pair of shapes of an earlier one is turned onto the other axis (leaving and arriving on
 *   the sides the earlier connection does not use) where the shapes are clear of each other by `GAP` along that axis and no
 *   other shape is in the way, so the two meet each shape on different sides. Where they are not, both share sides and
 *   are kept apart by their points.
 * - Where connections share a side they are ordered by where their other end lies along it (so they do not cross), then
 *   departures before arrivals by the right-hand rule, then by drawing order.
 * - The middle stretch of a connection with three stretches moves along `TRACK` steps until it shares no stretch with a
 *   connection placed before it (a back connection moves further out only), so the tracks in one corridor are parallel.
 *   Connections that share a source or a target may share a stretch under `merge`.
 * - Every coordinate is a whole number and every choice is a function of the input order, so the server
 *   (`backend/app/modules/workflow_capture/connection_separation.py`) gives the same paths; `connectionSeparationCases.json`
 *   holds the cases both are tested against.
 * - A shared stretch that cannot be avoided is left and is listed by `lineOverlaps`.
 */
import type { ConnectionRouting } from "./types";

export type Point = [number, number];
export type Box = [number, number, number, number];
export type Outline = "rect" | "diamond" | "circle";

/** One connection of a drawing: its routed path and the two shapes it joins (see the server module for the fields). */
export interface Connection {
  id: string;
  source: string;
  target: string;
  points: readonly Point[];
  origin: Box;
  destination: Box;
  originKey: string;
  destinationKey: string;
  originOutline?: Outline;
  destinationOutline?: Outline;
  fixed?: boolean;
}

/** The most space between two points on one side, a track and the next, and the largest jog drawn at an angle. */
const SLOT = 12;
const TRACK = 6;
const JOG = 24;
/** The least a stretch next to a moved track keeps, and the most tracks tried. */
const MARGIN = 4;
const TRACKS = 8;
/** The clear distance between two shapes a connection turned onto other sides needs to run between them. */
const GAP = 20;

type Face = "right" | "left" | "bottom" | "top";
const FACE_OF: Record<string, Face> = { "1,0": "right", "-1,0": "left", "0,1": "bottom", "0,-1": "top" };
/** The side of a face (the sign along it) on which the connections that leave it travel on their right hand. */
const DEPARTURE_SIDE: Record<Face, number> = { right: 1, left: -1, bottom: -1, top: 1 };
const horizontal = (face: Face) => face === "left" || face === "right";

const sign = (value: number) => (value > 0 ? 1 : value < 0 ? -1 : 0);
const whole = (value: number): number => Math.floor(value + 0.5);
const same = (a: Point, b: Point) => a[0] === b[0] && a[1] === b[1];

/** The unit step from `a` to `b` when they differ along exactly one axis, else `null`. */
function direction(a: Point, b: Point): Point | null {
  const dx = sign(b[0] - a[0]);
  const dy = sign(b[1] - a[1]);
  return (dx === 0) !== (dy === 0) ? [dx, dy] : null;
}

const faceOf = (step: Point): Face => FACE_OF[`${step[0] + 0},${step[1] + 0}`];
/** The positive unit step across a direction: the way a point on a side is offset. */
const across = (step: Point): Point => [Math.abs(step[1]), Math.abs(step[0])];
const add = (point: Point, step: Point, amount: number): Point => [point[0] + step[0] * amount, point[1] + step[1] * amount];
const opposite = (step: Point): Point => [-step[0] + 0, -step[1] + 0];

/** The offsets from the middle of a side of `length` for `count` points spread evenly about it. */
function offsetsFor(count: number, length: number): number[] {
  if (count < 2) return Array.from({ length: count }, () => 0);
  const spacing = Math.min(SLOT, Math.floor(Math.floor(length / (count + 1)) / 2) * 2);
  const half = Math.floor(spacing / 2);
  return Array.from({ length: count }, (_, number) => (2 * number - (count - 1)) * half);
}

/** How far inside its box the outline of a shape is at `offset` along `face`. */
function inset(outline: Outline, box: Box, face: Face, offset: number): number {
  if (outline === "rect" || offset === 0) return 0;
  const crossing = horizontal(face) ? box[2] : box[3];
  const along = horizontal(face) ? box[3] : box[2];
  const reach = crossing / 2;
  const side = along / 2;
  if (Math.abs(offset) >= side) return whole(reach);
  if (outline === "diamond") return whole((reach * Math.abs(offset)) / side);
  const ratio = reach / side;
  return whole(reach - Math.sqrt(Math.max(0, reach * reach - offset * offset * ratio * ratio)));
}

type Role = "dep" | "arr";
interface Member { number: number; role: Role }

/** The ends on each side of each shape, in connection order. */
function endsOf(connections: readonly Connection[]): Map<string, { face: Face; members: Member[] }> {
  const found = new Map<string, { face: Face; members: Member[] }>();
  const put = (key: string, face: Face, member: Member) => {
    const id = `${key}\u0000${face}`;
    const list = found.get(id);
    if (list) list.members.push(member);
    else found.set(id, { face, members: [member] });
  };
  connections.forEach((c, number) => {
    if (c.fixed || c.points.length < 2 || c.originKey === c.destinationKey) return;
    const first = direction(c.points[0], c.points[1]);
    const last = direction(c.points[c.points.length - 2], c.points[c.points.length - 1]);
    if (first === null || last === null) return;
    put(c.originKey, faceOf(first), { number, role: "dep" });
    put(c.destinationKey, faceOf(opposite(last)), { number, role: "arr" });
  });
  return found;
}

/** The offset along its side of each end that has its own point, keyed `number:role`. */
function slotOffsets(connections: readonly Connection[], merging: boolean): Map<string, number> {
  const chosen = new Map<string, number>();
  for (const { face, members } of endsOf(connections).values()) {
    const side = (role: Role) => (role === "dep" ? DEPARTURE_SIDE[face] : -DEPARTURE_SIDE[face]);
    const rank = (m: Member) => {
      const c = connections[m.number];
      const other = m.role === "dep" ? c.destination : c.origin;
      return horizontal(face) ? 2 * other[1] + other[3] : 2 * other[0] + other[2];
    };
    const ranked = [...members].sort((a, b) => rank(a) - rank(b) || side(a.role) - side(b.role) || a.number - b.number);
    const groups: Member[][] = [];
    if (merging) {
      for (const role of new Set(ranked.map((m) => m.role))) groups.push(ranked.filter((m) => m.role === role));
    } else {
      for (const m of ranked) groups.push([m]);
    }
    const first = connections[members[0].number];
    const box = members[0].role === "dep" ? first.origin : first.destination;
    const offsets = offsetsFor(groups.length, horizontal(face) ? box[3] : box[2]);
    groups.forEach((group, index) => {
      for (const m of group) chosen.set(`${m.number}:${m.role}`, offsets[index]);
    });
  }
  return chosen;
}

/** The path of `c` with its first end moved `start` and its last end moved `end` along their sides. */
function moved(c: Connection, start: number, end: number): Point[] {
  const points = c.points.map((p): Point => [p[0], p[1]]);
  const first = direction(points[0], points[1]);
  const last = direction(points[points.length - 2], points[points.length - 1]);
  if (first === null || last === null) return points;
  const acrossStart = across(first);
  const acrossEnd = across(last);
  const pullStart = inset(c.originOutline ?? "rect", c.origin, faceOf(first), start);
  const pullEnd = inset(c.destinationOutline ?? "rect", c.destination, faceOf(opposite(last)), end);
  const n = points.length;
  if (n === 2) {
    const a = add(add(points[0], acrossStart, start), first, -pullStart);
    const b = add(add(points[1], acrossEnd, end), last, pullEnd);
    if (start === end) return [a, b];
    const length = (b[0] - a[0]) * first[0] + (b[1] - a[1]) * first[1];
    const jog = end - start;
    if (length - Math.abs(jog) >= 2 * MARGIN) {
      const before = add(a, first, Math.floor((length - Math.abs(jog)) / 2));
      return [a, before, add(add(before, first, Math.abs(jog)), acrossStart, jog), b];
    }
    const middle = add(a, first, Math.floor(length / 2));
    return [a, middle, add(middle, acrossStart, jog), b];
  }
  points[0] = add(add(points[0], acrossStart, start), first, -pullStart);
  points[1] = add(points[1], acrossStart, start);
  points[n - 1] = add(add(points[n - 1], acrossEnd, end), last, pullEnd);
  points[n - 2] = add(points[n - 2], acrossEnd, end);
  return points;
}

type Segment = [Point, Point];

/** The straight stretches of a path that run along an axis. */
function segmentsOf(points: readonly Point[]): Segment[] {
  const found: Segment[] = [];
  for (let i = 1; i < points.length; i++) {
    const a = points[i - 1];
    const b = points[i];
    if (!same(a, b) && (a[0] === b[0] || a[1] === b[1])) found.push([a, b]);
  }
  return found;
}

/** Whether two stretches lie on one line and cover some of the same length. */
function shares(a: Segment, b: Segment): boolean {
  const run = (s: Segment, axis: 0 | 1): [number, number] => [Math.min(s[0][axis], s[1][axis]), Math.max(s[0][axis], s[1][axis])];
  if (a[0][0] === a[1][0] && b[0][0] === b[1][0] && a[0][0] === b[0][0]) {
    const [aLow, aHigh] = run(a, 1);
    const [bLow, bHigh] = run(b, 1);
    return Math.min(aHigh, bHigh) > Math.max(aLow, bLow);
  }
  if (a[0][1] === a[1][1] && b[0][1] === b[1][1] && a[0][1] === b[0][1]) {
    const [aLow, aHigh] = run(a, 0);
    const [bLow, bHigh] = run(b, 0);
    return Math.min(aHigh, bHigh) > Math.max(aLow, bLow);
  }
  return false;
}

const excused = (a: Connection, b: Connection, merging: boolean) => merging && (a.source === b.source || a.target === b.target);

/** Whether a path has three stretches at right angles, the first and last along one axis (a middle stretch to move). */
function hasTrack(points: readonly Point[]): boolean {
  if (points.length !== 4) return false;
  const out = direction(points[0], points[1]);
  const back = direction(points[2], points[3]);
  if (out === null || back === null || direction(points[1], points[2]) === null) return false;
  return same(back, out) || same(back, opposite(out));
}

const length = (a: Point, b: Point) => Math.abs(b[0] - a[0]) + Math.abs(b[1] - a[1]);

/** Moves the middle stretch of each connection that has one until it shares no stretch with one placed before it. */
function trackPaths(connections: readonly Connection[], paths: Point[][], merging: boolean): void {
  const movable = paths.map((path, number) => (!connections[number].fixed && hasTrack(path) ? number : -1)).filter((n) => n >= 0);
  const waiting = new Set(movable);
  const placed = new Set(paths.map((_, number) => number).filter((number) => !waiting.has(number)));
  for (const number of movable) {
    const path = paths[number];
    const out = direction(path[0], path[1]) as Point;
    const back = direction(path[2], path[3]) as Point;
    const goes = same(back, out);
    const first = length(path[0], path[1]);
    const last = length(path[2], path[3]);
    const tries = [0];
    for (let step = 1; step <= TRACKS; step++) {
      tries.push(step * TRACK);
      if (goes) tries.push(-step * TRACK);
    }
    for (const amount of tries) {
      if (goes && (first + amount < MARGIN || last - amount < MARGIN)) continue;
      const candidate: Point[] = [path[0], add(path[1], out, amount), add(path[2], out, amount), path[3]];
      const mine = segmentsOf(candidate);
      const clear = ![...placed].some(
        (other) => !excused(connections[number], connections[other], merging) && mine.some((a) => segmentsOf(paths[other]).some((b) => shares(a, b))),
      );
      if (clear) {
        paths[number] = candidate;
        break;
      }
    }
    placed.add(number);
  }
}

/** A three-stretch path whose middle stretch is a short jog, drawn at 45 degrees where the stretches either side are long. */
function angled(path: Point[]): Point[] {
  if (path.length !== 4) return path;
  const out = direction(path[0], path[1]);
  const back = direction(path[2], path[3]);
  const jog = length(path[1], path[2]);
  if (out === null || back === null || !same(back, out) || direction(path[1], path[2]) === null || jog > JOG) return path;
  const half = Math.floor(jog / 2);
  if (length(path[0], path[1]) < half || length(path[2], path[3]) < jog - half + MARGIN) return path;
  return [path[0], add(path[1], out, -half), add(path[2], out, jog - half), path[3]];
}

/** A path without repeated points or points in the middle of a straight run. */
function tidy(points: readonly Point[]): Point[] {
  const found: Point[] = [];
  for (const point of points) {
    if (found.length === 0 || !same(found[found.length - 1], point)) found.push(point);
  }
  if (found.length < 2) return found.map((p): Point => [p[0] + 0, p[1] + 0]);
  const kept: Point[] = [found[0]];
  for (let index = 1; index < found.length - 1; index++) {
    const stepIn = direction(kept[kept.length - 1], found[index]);
    const stepOut = direction(found[index], found[index + 1]);
    if (stepIn === null || stepOut === null || !same(stepIn, stepOut)) kept.push(found[index]);
  }
  kept.push(found[found.length - 1]);
  return kept.map((p): Point => [p[0] + 0, p[1] + 0]);
}

/** The side a connection leaves its origin from and the side it arrives on, or `null` where either is not along an axis. */
function facesOf(c: Connection): [Face, Face] | null {
  if (c.fixed || c.points.length < 2 || c.originKey === c.destinationKey) return null;
  const first = direction(c.points[0], c.points[1]);
  const last = direction(c.points[c.points.length - 2], c.points[c.points.length - 1]);
  if (first === null || last === null) return null;
  return [faceOf(first), faceOf(opposite(last))];
}

/**
 * The path of a connection on the axis the earlier connection between the same shapes does not use, or `null` without
 * room. Both shapes are met at the middle of a side; the path is straight where the middles line up and a Z otherwise.
 */
function turnedPath(c: Connection, earlier: [Face, Face]): Point[] | null {
  const a = c.origin;
  const b = c.destination;
  if (horizontal(earlier[0])) {
    let y0: number;
    let y1: number;
    if (b[1] + b[3] + GAP <= a[1]) [y0, y1] = [a[1], b[1] + b[3]];
    else if (a[1] + a[3] + GAP <= b[1]) [y0, y1] = [a[1] + a[3], b[1]];
    else return null;
    const x0 = a[0] + Math.floor(a[2] / 2);
    const x1 = b[0] + Math.floor(b[2] / 2);
    if (x0 === x1) return [[x0, y0], [x1, y1]];
    const middle = Math.floor((y0 + y1) / 2);
    return [[x0, y0], [x0, middle], [x1, middle], [x1, y1]];
  }
  let x0: number;
  let x1: number;
  if (b[0] + b[2] + GAP <= a[0]) [x0, x1] = [a[0], b[0] + b[2]];
  else if (a[0] + a[2] + GAP <= b[0]) [x0, x1] = [a[0] + a[2], b[0]];
  else return null;
  const y0 = a[1] + Math.floor(a[3] / 2);
  const y1 = b[1] + Math.floor(b[3] / 2);
  if (y0 === y1) return [[x0, y0], [x1, y1]];
  const middle = Math.floor((x0 + x1) / 2);
  return [[x0, y0], [middle, y0], [middle, y1], [x1, y1]];
}

/** Whether an axis-aligned path passes through the inside of a box. */
function crosses(path: readonly Point[], box: Box): boolean {
  const [left, top, right, bottom] = [box[0], box[1], box[0] + box[2], box[1] + box[3]];
  for (let index = 1; index < path.length; index++) {
    const [x0, y0] = path[index - 1];
    const [x1, y1] = path[index];
    if (Math.min(x0, x1) < right && Math.max(x0, x1) > left && Math.min(y0, y1) < bottom && Math.max(y0, y1) > top) return true;
  }
  return false;
}

/** The connections with each one that returns along an earlier connection's two sides turned onto the other axis. */
function turnBackConnections(connections: readonly Connection[]): Connection[] {
  const turned = [...connections];
  const shapes = new Map<string, Box>();
  for (const c of connections) {
    shapes.set(c.originKey, c.origin);
    shapes.set(c.destinationKey, c.destination);
  }
  connections.forEach((c, number) => {
    const mine = facesOf(c);
    if (mine === null) return;
    for (const other of connections.slice(0, number)) {
      const theirs = facesOf(other);
      if (theirs === null || other.originKey !== c.destinationKey || other.destinationKey !== c.originKey) continue;
      // `c` leaves the side `other` arrives on, or arrives on the side `other` leaves.
      if (mine[0] === theirs[1] || mine[1] === theirs[0]) {
        const path = turnedPath(c, theirs);
        const clear = path !== null && [...shapes].every(([key, box]) => key === c.originKey || key === c.destinationKey || !crosses(path, box));
        if (path !== null && clear && facesOf({ ...c, points: path }) !== null) turned[number] = { ...c, points: path };
      }
      return;
    }
  });
  return turned;
}

/**
 * The paths of a drawing's connections with each given its own place on a shape and its own track.
 *
 * @param input The connections in drawing order, each with the path the router gave it.
 * @param routing `merge` or `separate` (see the module notes).
 * @returns `{connection id: path}` for every connection; a connection left as routed has its path unchanged.
 */
export function separate(input: readonly Connection[], routing: ConnectionRouting = "merge"): Map<string, Point[]> {
  const merging = routing !== "separate";
  const connections = turnBackConnections(input);
  const slots = slotOffsets(connections, merging);
  const touched = new Set<number>();
  const paths = connections.map((c, number) => {
    const start = slots.get(`${number}:dep`) ?? 0;
    const end = slots.get(`${number}:arr`) ?? 0;
    if (start !== 0 || end !== 0) {
      touched.add(number);
      return moved(c, start, end);
    }
    return c.points.map((p): Point => [p[0], p[1]]);
  });
  trackPaths(connections, paths, merging);
  return new Map(connections.map((c, number) => [c.id, tidy(touched.has(number) ? angled(paths[number]) : paths[number])]));
}

/**
 * The pairs of connections that share a stretch of line, one entry each.
 *
 * @param connections `{ id, source, target, points }` for each connection, in drawing order.
 * @param routing Under `merge`, connections that share a source or a target are not reported.
 */
export function lineOverlaps(
  connections: readonly { id: string; source: string; target: string; points: readonly Point[] }[],
  routing: ConnectionRouting = "merge",
): string[] {
  const merging = routing !== "separate";
  const found: string[] = [];
  connections.forEach((a, number) => {
    for (const b of connections.slice(number + 1)) {
      if (merging && (a.source === b.source || a.target === b.target)) continue;
      if (segmentsOf(a.points).some((s) => segmentsOf(b.points).some((t) => shares(s, t)))) {
        found.push(`connection ${a.id} shares a stretch of line with connection ${b.id}`);
      }
    }
  });
  return found;
}
