/**
 * Module: modules/workflow_capture/blueprintLayout
 *
 * Where everything of a service blueprint is drawn: the grid of lanes and stages, the three lines, the box of each step
 * and the path of each connection.
 *
 * Responsibilities: `layout`, a pure function of the blueprint's content and the words that mark its steps.
 *
 * Design decisions:
 * - The server draws downloads by the same rules (`backend/app/modules/workflow_capture/blueprint_layout.py`), and both
 *   are tested against `blueprintDrawingCases.json`, so a change is made in both. Its field names are the server's, so
 *   the cases compare directly. Every number is a whole number.
 * - A column has a fixed width and text is wrapped to it, so long text makes a row taller and never a grid wider.
 * - Rows are the lanes grouped by area, in the order of the workflow's areas; a lane with no area comes after the last
 *   area. An area with a line above it draws the line (with the area's own words) above its first lane, or above the first
 *   lane of a later area when it has none; a line no lane follows is drawn at the bottom.
 * - A connection between neighbouring steps of one stage runs straight, unless it has words; one that would cross another
 *   step of that stage, or that has words, runs beside the column instead, in the free corridor between two columns.
 * - Words on a connection and the names of the lines are text the layout places, so no text meets another text, a step or a
 *   line. The words of a connection wrap to `LABEL_CHARS` characters and `LABEL_LINES` lines, the last ending with an
 *   ellipsis (`label_full` keeps the whole text for a tooltip). A corridor grows to the width of those lines and
 *   `choose` takes the best place beside the connection, the words with the fewest free places first: every free place along each side of each straight stretch
 *   is scored by its clearance to everything else drawn (a place nearer another connection, step or text than `NEAR`
 *   loses to any place with more room, so words never read as belonging to a neighbouring line), then by the stretch (the
 *   middle one first) and by closeness to the middle of it; equal places are told apart by side (left of an upward
 *   line, right of a downward one), so the same diagram always draws the same. `overlaps` reports any text that still
 *   meets something or is nearer another connection than its own. A text's width is estimated (`textWidth`), the same on
 *   the server, so both agree to the pixel.
 * - Each connection is then given its own place on a side of its steps and its own track by `separate`, as the workflow's
 *   `connection_routing` says (`merge` when omitted), before any words are placed.
 * - The names of the three lines of a blueprint are written in the header column, at the right edge or not at all
 *   (`line_names`); the band of a line grows to the lines of its name.
 * - A step with no lane, or no stage, in effect is drawn in an implicit lane ("No lane", the first row, above any area's line) and an
 *   implicit stage ("No stage", the first column), each present only while a step uses it and never stored: the
 *   step keeps a null lane or stage in the data. The two are independent, and `implicit` marks them in the result.
 *
 * Dependencies: `bpmnShapes.wrapLabel`, `connectionSeparation`.
 */
import { wrapLabel } from "./bpmnShapes";
import { lineOverlaps, separate, type Connection } from "./connectionSeparation";
import type { ConnectionRouting, FlowKind, LineNames } from "./types";

/** The ids and names of the implicit stage and lane; a stored id is never one of these. */
export const IMPLICIT_STAGE_ID = "implicit-stage";
export const IMPLICIT_LANE_ID = "implicit-lane";
export const IMPLICIT_STAGE_NAME = "No stage";
export const IMPLICIT_LANE_NAME = "No lane";

export const HEADER_WIDTH = 150;
export const STAGE_HEIGHT = 40;
export const CELL_WIDTH = 180;
export const PAD = 10;
export const GAP = 8;
export const LINE_BAND = 24;
export const MIN_LANE_HEIGHT = 64;
export const TEXT_LINE = 14;
export const MARKER_LINE = 12;
export const STEP_PAD = 6;
export const STEP_WIDTH = CELL_WIDTH - 2 * PAD;
const STEP_CHARS = 23;
const MARKER_CHARS = 27;
const STAGE_CHARS = 27;
const LANE_CHARS = 21;

/** The words on a connection: font size, distance between lines, characters to a line and most lines. */
export const LABEL_SIZE = 10;
export const LABEL_STEP = MARKER_LINE;
const LABEL_CHARS = 14;
const LABEL_LINES = 3;
/** The name of a line: font size, distance between lines, characters to a line, most lines and distance from the edge. */
export const LINE_NAME_SIZE = 9;
export const LINE_NAME_STEP = 11;
const LINE_NAME_CHARS = 28;
const LINE_NAME_LINES = 2;
const LINE_NAME_INSET = 6;
/** Space kept between a text and what it is beside, and added to a corridor beyond the width of its widest words. */
const CLEAR = 4;
const ROOM_PAD = 8;
/** The room words need beside another connection, a step or a text before a place with more room is preferred, and the room beyond which more makes no difference. */
const NEAR = 8;
const FREE_CAP = 12;

const DASH: Partial<Record<FlowKind, string>> = { message: "6 4", association: "2 3", failure: "4 2" };
export interface LayoutContent {
  line_names?: LineNames;
  connection_routing?: ConnectionRouting;
  areas: { id: string; name: string; line_above: boolean; line_label: string }[];
  lanes: { id: string; name: string; area_id: string | null }[];
  stages: { id: string; name: string }[];
  steps: { id: string; name: string; lane_id: string | null; stage_id: string | null; children?: number }[];
  flows: { id: string; source_step_id: string; target_step_id: string; flow_kind: FlowKind; label: string }[];
}

export interface PlacedStep {
  id: string;
  x: number;
  y: number;
  width: number;
  height: number;
  lines: string[];
  marker_lines: string[];
}

export interface TextBox { x: number; y: number; width: number; height: number }
export type Anchor = "start" | "middle" | "end";

export interface Layout {
  width: number;
  height: number;
  stages: { id: string; x: number; width: number; lines: string[]; implicit: boolean }[];
  lanes: { id: string; y: number; height: number; lines: string[]; implicit: boolean }[];
  lines: { name: string; y: number; lines: string[]; anchor: Anchor; x: number; box: TextBox | null }[];
  steps: PlacedStep[];
  flows: {
    id: string; source: string; target: string; points: [number, number][]; dash: string | null; arrow: boolean; label: string[];
    label_full: string; label_box: TextBox | null; label_anchor: Anchor; label_x: number; label_y: number;
  }[];
}

type Box = PlacedStep & { stage: number };
type Rect = [number, number, number, number];
type Placed = Layout["flows"][number];

const half = (value: number) => Math.floor(value / 2);
const sign = (value: number) => (value > 0 ? 1 : value < 0 ? -1 : 0);

/** The width a text of `size` takes, estimated at 0.55 em a character (a whole number, rounded up). */
export function textWidth(text: string, size: number): number {
  return Math.floor((Array.from(text).length * size * 11) / 20) + 1;
}

const blockWidth = (lines: readonly string[], size: number) => Math.max(0, ...lines.map((line) => textWidth(line, size)));

function stepBox(step: LayoutContent["steps"][number], marker: string) {
  const lines = wrapLabel(step.name, STEP_CHARS, 3);
  const markers = wrapLabel(marker, MARKER_CHARS, 2);
  let height = 2 * STEP_PAD + Math.max(1, lines.length) * TEXT_LINE;
  if (markers.length > 0) height += 4 + markers.length * MARKER_LINE;
  return { id: step.id, width: STEP_WIDTH, height, lines, marker_lines: markers };
}

/**
 * The corners of a connection between two placed steps. `column` is the steps of the source's stage; `labelled` is whether
 * it has words, which it carries beside the column and never between two steps.
 */
function path(source: Box, target: Box, column: readonly Box[], labelled: boolean): [number, number][] {
  const centre = source.x + half(source.width);
  const middle = source.y + half(source.height);
  const targetMiddle = target.y + half(target.height);
  const right = source.x + source.width;
  if (source.id === target.id) {
    const beside = right + half(PAD);
    const above = source.y - half(GAP);
    return [[right, middle], [beside, middle], [beside, above], [centre, above], [centre, source.y]];
  }
  if (source.stage === target.stage) {
    const downwards = target.y > source.y;
    const [upper, lower] = downwards ? [source, target] : [target, source];
    const top = upper.y + upper.height;
    if (!labelled && !column.some((box) => box.y >= top && box.y < lower.y)) {
      return downwards
        ? [[centre, source.y + source.height], [centre, target.y]]
        : [[centre, source.y], [centre, target.y + target.height]];
    }
    const beside = right + half(PAD);
    return [[right, middle], [beside, middle], [beside, targetMiddle], [target.x + target.width, targetMiddle]];
  }
  const forwards = target.stage > source.stage;
  const start = forwards ? right : source.x;
  const end = forwards ? target.x : target.x + target.width;
  if (middle === targetMiddle) return [[start, middle], [end, targetMiddle]];
  const gutter = forwards ? start + PAD : start - PAD;
  return [[start, middle], [gutter, middle], [gutter, targetMiddle], [end, targetMiddle]];
}

/** The index of the segment that carries a connection's words by preference: the middle one. */
const labelSegment = (points: readonly [number, number][]) => Math.max(0, half(points.length) - 1);

/** The room a straight stroke takes (1.5 wide), as a rectangle. */
const bar = (x1: number, y1: number, x2: number, y2: number): Rect => [
  Math.min(x1, x2) - 1, Math.min(y1, y2) - 1, Math.max(x1, x2) + 1, Math.max(y1, y2) + 1,
];

/** The room the arrow head at the end of a connection takes. */
function head(points: readonly [number, number][]): Rect {
  const [x, y] = points[points.length - 1];
  const [beforeX, beforeY] = points[points.length - 2];
  const across = sign(x - beforeX);
  const down = sign(y - beforeY);
  const xs = [x, x - 8 * across - 4 * down, x - 8 * across + 4 * down];
  const ys = [y, y - 8 * down - 4 * across, y - 8 * down + 4 * across];
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
}

const meets = (a: Rect, b: Rect) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];
const boxRect = (box: TextBox): Rect => [box.x, box.y, box.x + box.width, box.y + box.height];
const length = (a: readonly number[], b: readonly number[]) => Math.abs(b[0] - a[0]) + Math.abs(b[1] - a[1]);

/** The room a stroke takes: one rectangle for a straight one, a run of small ones along an angled one. */
function strokes(x1: number, y1: number, x2: number, y2: number): Rect[] {
  if (x1 === x2 || y1 === y2) return [bar(x1, y1, x2, y2)];
  const pieces = Math.floor((Math.max(Math.abs(x2 - x1), Math.abs(y2 - y1)) + 3) / 4);
  const at = (n: number): [number, number] => [x1 + Math.floor(((x2 - x1) * n) / pieces), y1 + Math.floor(((y2 - y1) * n) / pieces)];
  return Array.from({ length: pieces }, (_, n) => bar(...at(n), ...at(n + 1)));
}

/**
 * Everything a text may not meet, as `[what, room]`: the steps, every stroke of every connection and its head, the rules of
 * the grid, the dotted lines, the names of the lines and the words already placed.
 */
function obstacles(drawn: Layout): [string, Rect][] {
  const { width, height } = drawn;
  const found: [string, Rect][] = drawn.steps.map((step) => [`step ${step.id}`, boxRect(step)]);
  for (const flow of drawn.flows) {
    flow.points.slice(1).forEach(([bx, by], index) => {
      const [ax, ay] = flow.points[index];
      for (const room of strokes(ax, ay, bx, by)) found.push([`connection ${flow.id}`, room]);
    });
    if (flow.arrow) found.push([`connection ${flow.id}`, head(flow.points)]);
    if (flow.label_box) found.push([`words of connection ${flow.id}`, boxRect(flow.label_box)]);
  }
  found.push(["rule", bar(0, STAGE_HEIGHT, width, STAGE_HEIGHT)]);
  found.push(["rule", bar(HEADER_WIDTH, 0, HEADER_WIDTH, height)]);
  for (const stage of drawn.stages) found.push(["rule", bar(stage.x + stage.width, 0, stage.x + stage.width, height)]);
  for (const lane of drawn.lanes) found.push(["rule", bar(0, lane.y + lane.height, width, lane.y + lane.height)]);
  for (const line of drawn.lines) {
    found.push([`line ${line.name}`, bar(0, line.y, width, line.y)]);
    if (line.box) found.push([`name of line ${line.name}`, boxRect(line.box)]);
  }
  return found;
}

/** 0, 4, -4, 8, -8 ... up to `reach`. */
function offsets(reach: number): number[] {
  const found = [0];
  for (let step = 4; step <= reach; step += 4) found.push(step, -step);
  return found;
}

/** A place for words: the room, the anchor of the text, the anchor's x, the stretch's rank and the offset from the stretch's middle. */
type Candidate = [Rect, Anchor, number, number, number];

/**
 * Where the words of a connection may go: beside each straight stretch (the preferred one first, then the longest), on both
 * sides, from the middle of the stretch outwards, the side that follows the direction of the stretch first (right of a
 * downward one, left of an upward one). The anchor is that of the text (`start` and `end` are against the connection,
 * `middle` above or below it). `wider` also offers places beyond the ends of the stretch, where a neighbouring connection
 * may have left room.
 */
function candidates(points: readonly [number, number][], width: number, height: number, wider = false): Candidate[] {
  const extra = wider ? 2 : 1;
  const pairs = points.slice(1).map((b, index) => [points[index], b] as const);
  const preferred = labelSegment(points);
  const order = pairs.map((_, index) => index).filter((index) => length(pairs[index][0], pairs[index][1]) > 0 && (pairs[index][0][0] === pairs[index][1][0] || pairs[index][0][1] === pairs[index][1][1]))
    .sort((i, j) => Number(i !== preferred) - Number(j !== preferred) || length(pairs[j][0], pairs[j][1]) - length(pairs[i][0], pairs[i][1]) || i - j);
  const found: Candidate[] = [];
  order.forEach((index, rank) => {
    const [[ax, ay], [bx, by]] = pairs[index];
    if (ax === bx) {
      const low = Math.min(ay, by);
      const high = Math.max(ay, by);
      const sides: Anchor[] = by > ay ? ["start", "end"] : ["end", "start"];
      const middle = half(low + high) - half(height);
      const reach = half(high - low) + extra * height;
      for (const side of sides) {
        const x0 = side === "start" ? ax + CLEAR : ax - CLEAR - width;
        for (const offset of offsets(reach)) {
          const y0 = middle + offset;
          found.push([[x0, y0, x0 + width, y0 + height], side, side === "start" ? x0 : x0 + width, rank, offset]);
        }
      }
    } else {
      const left = Math.min(ax, bx);
      const right = Math.max(ax, bx);
      const middle = half(left + right) - half(width);
      const reach = half(right - left) + half(extra * width);
      for (const y0 of [ay - CLEAR - height, ay + CLEAR]) {
        for (const offset of offsets(reach)) {
          const x0 = middle + offset;
          found.push([[x0, y0, x0 + width, y0 + height], "middle", x0 + half(width), rank, offset]);
        }
      }
    }
  });
  return found;
}

/** The room between two rectangles that do not meet: the larger of the horizontal and the vertical gap, 0 if they touch. */
const gap = (a: Rect, b: Rect) => Math.max(Math.max(b[0] - a[2], a[0] - b[2], 0), Math.max(b[1] - a[3], a[1] - b[3], 0));

/**
 * The rectangles a text may not meet, indexed by cells of `CELL` units, so a place is checked against its neighbourhood only.
 * A `Taken` made with a `parent` also holds the parent's rectangles, which it never changes.
 */
class Taken {
  static readonly CELL = 32;
  private readonly items: [string, Rect][] = [];
  private readonly cells = new Map<string, number[]>();
  private readonly named = new Map<string, Rect[]>();

  constructor(items: readonly [string, Rect][] = [], private readonly parent: Taken | null = null) {
    for (const [what, rect] of items) this.add(what, rect);
  }

  /** Adds a rectangle, named by what it is. */
  add(what: string, rect: Rect): void {
    const index = this.items.length;
    this.items.push([what, rect]);
    this.named.set(what, [...(this.named.get(what) ?? []), rect]);
    const size = Taken.CELL;
    for (let cx = Math.floor(rect[0] / size); cx <= Math.floor(rect[2] / size); cx += 1) {
      for (let cy = Math.floor(rect[1] / size); cy <= Math.floor(rect[3] / size); cy += 1) {
        const key = `${cx},${cy}`;
        const list = this.cells.get(key);
        if (list) list.push(index); else this.cells.set(key, [index]);
      }
    }
  }

  /** Every rectangle that meets `rect` grown by `margin`, and possibly others beside it. */
  near(rect: Rect, margin = 0): [string, Rect][] {
    const size = Taken.CELL;
    const found = new Set<number>();
    for (let cx = Math.floor((rect[0] - margin) / size); cx <= Math.floor((rect[2] + margin) / size); cx += 1) {
      for (let cy = Math.floor((rect[1] - margin) / size); cy <= Math.floor((rect[3] + margin) / size); cy += 1) {
        for (const index of this.cells.get(`${cx},${cy}`) ?? []) found.add(index);
      }
    }
    const items = [...found].map((index) => this.items[index]);
    return this.parent ? [...items, ...this.parent.near(rect, margin)] : items;
  }

  /** Whether `rect` meets any rectangle held. */
  meets(rect: Rect): boolean {
    return this.near(rect).some(([, other]) => meets(rect, other));
  }

  /** The rectangles held under one name. */
  rectsOf(what: string): Rect[] {
    const own = this.named.get(what) ?? [];
    return this.parent ? [...own, ...this.parent.rectsOf(what)] : own;
  }
}

/** How many places beside a connection are free of everything already drawn. */
function freePlaces(points: readonly [number, number][], lines: readonly string[], taken: Taken): number {
  return candidates(points, blockWidth(lines, LABEL_SIZE), lines.length * LABEL_STEP).filter((c) => !taken.meets(c[0])).length;
}

/** The best of the free places and its quality, as `choose` ranks them, or `undefined` when there are none. */
function best(free: Candidate[], taken: Taken, own: string): [number, Candidate] | undefined {
  if (free.length === 0) return undefined;
  const strokes = taken.rectsOf(own);
  const keyOf = (candidate: Candidate, index: number): number[] => {
    const around = taken.near(candidate[0], FREE_CAP).filter(([what]) => what !== own && what !== "rule");
    const room = Math.min(FREE_CAP, ...around.map(([, rect]) => gap(candidate[0], rect)));
    const belongs = strokes.length === 0 ? 0 : Math.min(...strokes.map((rect) => gap(candidate[0], rect)));
    return [room >= NEAR ? 0 : room >= Math.min(belongs, FREE_CAP) ? 1 : 2, -room, candidate[3], Math.abs(candidate[4]), index];
  };
  const before = (a: number[], b: number[]) => {
    const at = a.findIndex((value, index) => value !== b[index]);
    return at >= 0 && a[at] < b[at];
  };
  let chosen = free[0];
  let chosenKey = keyOf(chosen, 0);
  free.forEach((candidate, index) => {
    const key = keyOf(candidate, index);
    if (before(key, chosenKey)) { chosen = candidate; chosenKey = key; }
  });
  return [chosenKey[0], chosen];
}

/**
 * The place for the words of `flow` and how good it is: 0 a place `NEAR` clear of everything else, 1 a place at least as near
 * its own connection as to anything else, 2 a free place nearer another thing than its own connection, 3 a place that meets
 * something because none was free (the one that meets the fewest things).
 *
 * A free place is ranked by (1) that quality, (2) how much room it has beside it up to `FREE_CAP`, (3) its stretch of the
 * connection, (4) its distance from the middle of that stretch, (5) its order of generation (the side that follows the
 * direction of the stretch first).
 */
function choose(flow: Placed, taken: Taken): [number, Candidate] {
  const width = blockWidth(flow.label, LABEL_SIZE);
  const height = flow.label.length * LABEL_STEP;
  const own = `connection ${flow.id}`;
  const free = (list: Candidate[]) => list.filter((c) => !taken.meets(c[0]));
  const found = candidates(flow.points, width, height);
  let chosen = best(free(found), taken, own);
  if (chosen === undefined || chosen[0] === 2) {
    const beyond = best(free(candidates(flow.points, width, height, true)), taken, own);
    if (beyond !== undefined && (chosen === undefined || beyond[0] < chosen[0])) chosen = beyond;
  }
  if (chosen !== undefined) return chosen;
  let fewest = Infinity;
  let last = found[0];
  for (const candidate of found) {
    const count = taken.near(candidate[0]).filter(([, rect]) => meets(candidate[0], rect)).length;
    if (count < fewest) { fewest = count; last = candidate; }
  }
  return [3, last];
}

/**
 * Places the words of each flow in `order`, each against what the ones before took. Returns how many places were of quality
 * 3, 2 and 1 (the lower, the better, compared in that order) and the place of each flow by id.
 */
function placeAll(order: Placed[], base: Taken): { cost: number[]; places: Map<string, Candidate> } {
  const taken = new Taken([], base);
  const quality = [0, 0, 0, 0];
  const places = new Map<string, Candidate>();
  for (const flow of order) {
    const [tier, place] = choose(flow, taken);
    quality[tier] += 1;
    places.set(flow.id, place);
    taken.add(`words of connection ${flow.id}`, place[0]);
  }
  return { cost: [quality[3], quality[2], quality[1]], places };
}

/**
 * What a laid-out blueprint's texts (the words on connections and the names of lines) meet, one entry each: another text,
 * a step, a connection or its head, a rule of the grid or a dotted line; the words of a connection that are nearer another
 * connection than their own (checked for words beside their own connection; words that a crowded corridor forced away from it
 * have no better place); and each pair of connections that share a stretch of line (those that share a step may, under
 * `merge`). An empty list is a clean drawing.
 */
export function overlaps(drawn: Layout, routing: ConnectionRouting = "merge"): string[] {
  const texts: [string, TextBox][] = [
    ...drawn.flows.filter((flow) => flow.label_box).map((flow): [string, TextBox] => [`words of connection ${flow.id}`, flow.label_box as TextBox]),
    ...drawn.lines.filter((line) => line.box).map((line): [string, TextBox] => [`name of line ${line.name}`, line.box as TextBox]),
  ];
  const everything = obstacles(drawn);
  const found: string[] = lineOverlaps(drawn.flows, routing);
  for (const [what, box] of texts) {
    for (const [other, rect] of everything) {
      if (other !== what && meets(boxRect(box), rect)) found.push(`${what} meets ${other}`);
    }
  }
  for (const flow of drawn.flows) {
    if (!flow.label_box) continue;
    const room = boxRect(flow.label_box);
    const own = `connection ${flow.id}`;
    const ownGap = Math.min(...everything.filter(([what]) => what === own).map(([, rect]) => gap(room, rect)), Infinity);
    if (ownGap > CLEAR) continue;
    const nearer = everything
      .filter(([what]) => what.startsWith("connection ") && what !== own)
      .map(([what, rect]): [number, string] => [gap(room, rect), what])
      .filter(([distance]) => distance < ownGap);
    if (nearer.length > 0) {
      const [, what] = nearer.reduce((a, b) => (b[0] < a[0] || (b[0] === a[0] && b[1] < a[1]) ? b : a));
      found.push(`words of connection ${flow.id} are nearer ${what} than their own`);
    }
  }
  return found;
}

/**
 * @param content `lanes` and `stages` each in order, `steps` in outline order, `flows`, and `line_names`.
 * @param markers The words that mark each step, by step id.
 */
export function layout(content: LayoutContent, markers: Readonly<Record<string, readonly string[]>>): Layout {
  const mode = content.line_names ?? "header";
  const areaNumber = new Map(content.areas.map((area, number) => [area.id, number]));
  // A lane with no area comes after the last area; the sort is stable, so the lanes of one area keep their order.
  const ordered = [...content.lanes].sort(
    (a, b) => (areaNumber.get(a.area_id ?? "") ?? areaNumber.size) - (areaNumber.get(b.area_id ?? "") ?? areaNumber.size),
  );
  const laneIds = new Set(ordered.map((lane) => lane.id));
  const stageIds = new Set(content.stages.map((stage) => stage.id));
  const laneOf = (step: LayoutContent["steps"][number]) => (step.lane_id !== null && laneIds.has(step.lane_id) ? step.lane_id : IMPLICIT_LANE_ID);
  const stageOf = (step: LayoutContent["steps"][number]) => (step.stage_id !== null && stageIds.has(step.stage_id) ? step.stage_id : IMPLICIT_STAGE_ID);
  const rows = content.steps.some((step) => laneOf(step) === IMPLICIT_LANE_ID)
    ? [{ id: IMPLICIT_LANE_ID, name: IMPLICIT_LANE_NAME, area_id: null }, ...ordered] : ordered;
  const columns = content.steps.some((step) => stageOf(step) === IMPLICIT_STAGE_ID)
    ? [{ id: IMPLICIT_STAGE_ID, name: IMPLICIT_STAGE_NAME }, ...content.stages] : content.stages;
  const stageNumber = new Map(columns.map((stage, number) => [stage.id, number]));
  const cells = new Map<string, ReturnType<typeof stepBox>[]>();
  const stepStage = new Map<string, number>();
  const cell = (laneId: string, stageId: string) => JSON.stringify([laneId, stageId]);
  for (const step of content.steps) {
    const words = [...(markers[step.id] ?? [])];
    if (step.children) words.unshift(`${step.children} child step${step.children === 1 ? "" : "s"}`);
    const key = cell(laneOf(step), stageOf(step));
    cells.set(key, [...(cells.get(key) ?? []), stepBox(step, words.join(", "))]);
    stepStage.set(step.id, stageNumber.get(stageOf(step)) as number);
  }

  // The corridor right of a stage holds the words of the connections that leave it forwards or stay in it; one that
  // leaves backwards puts them in the corridor of the stage before. It is as wide as its widest words need.
  const wordsOf = new Map<string, string[]>();
  const room = columns.map(() => 0);
  for (const flow of content.flows) {
    const from = stepStage.get(flow.source_step_id);
    const to = stepStage.get(flow.target_step_id);
    if (from === undefined || to === undefined) continue;
    const lines = wrapLabel(flow.label, LABEL_CHARS, LABEL_LINES);
    if (lines.length === 0) continue;
    wordsOf.set(flow.id, lines);
    const strip = from <= to ? from : from - 1;
    room[strip] = Math.max(room[strip], blockWidth(lines, LABEL_SIZE) + ROOM_PAD);
  }

  const stages: Layout["stages"] = [];
  let edge = HEADER_WIDTH;
  columns.forEach((stage, number) => {
    stages.push({
      id: stage.id, x: edge, width: CELL_WIDTH + room[number], lines: wrapLabel(stage.name, STAGE_CHARS, 2),
      implicit: stage.id === IMPLICIT_STAGE_ID,
    });
    edge += CELL_WIDTH + room[number];
  });
  const width = stages.length > 0 ? edge : HEADER_WIDTH + CELL_WIDTH;

  const lanes: Layout["lanes"] = [];
  const lines: Layout["lines"] = [];
  const boxes: Box[] = [];
  const waiting: [number, string][] = content.areas
    .map((area, number): [number, string, boolean] => [number, area.line_label, area.line_above])
    .filter(([, , above]) => above).map(([number, label]) => [number, label]);
  let y = STAGE_HEIGHT;

  /** Draws each line that belongs above a lane of area number `area`, or every line left when `area` is `null`. */
  const drawLines = (area: number | null) => {
    while (waiting.length > 0 && (area === null || area >= waiting[0][0])) {
      const [, name] = waiting.shift() as [number, string];
      const written = mode === "hidden" ? [] : wrapLabel(name, LINE_NAME_CHARS, LINE_NAME_LINES);
      const band = Math.max(LINE_BAND, 16 + written.length * LINE_NAME_STEP);
      const lineY = y + band - 10;
      let box: TextBox | null = null;
      let x = LINE_NAME_INSET;
      if (written.length > 0) {
        const size = blockWidth(written, LINE_NAME_SIZE);
        x = mode === "header" ? LINE_NAME_INSET : width - 4;
        box = {
          x: mode === "header" ? x : x - size, y: lineY - 3 - written.length * LINE_NAME_STEP,
          width: size, height: written.length * LINE_NAME_STEP,
        };
      }
      lines.push({ name, y: lineY, lines: written, anchor: mode === "right" ? "end" : "start", x, box });
      y += band;
    }
  };

  for (const lane of rows) {
    if (lane.area_id !== null && areaNumber.has(lane.area_id)) drawLines(areaNumber.get(lane.area_id) as number);
    const name = wrapLabel(lane.name, LANE_CHARS, 4);
    let height = Math.max(MIN_LANE_HEIGHT, 2 * PAD + name.length * TEXT_LINE);
    for (const stage of stages) {
      let offset = PAD;
      for (const box of cells.get(cell(lane.id, stage.id)) ?? []) {
        boxes.push({ ...box, x: stage.x + PAD, y: y + offset, stage: stageNumber.get(stage.id) as number });
        offset += box.height + GAP;
      }
      height = Math.max(height, offset - GAP + PAD);
    }
    lanes.push({ id: lane.id, y, height, lines: name, implicit: lane.id === IMPLICIT_LANE_ID });
    y += height;
  }
  drawLines(null);

  const placed = new Map(boxes.map((box) => [box.id, box]));
  const flows: Layout["flows"] = [];
  const routed: Connection[] = [];
  for (const flow of content.flows) {
    const source = placed.get(flow.source_step_id);
    const target = placed.get(flow.target_step_id);
    if (!source || !target) continue;
    const box = (b: Box): [number, number, number, number] => [b.x, b.y, b.width, b.height];
    routed.push({
      id: flow.id, source: source.id, target: target.id, origin: box(source), destination: box(target),
      originKey: source.id, destinationKey: target.id,
      points: path(source, target, boxes.filter((b) => b.stage === source.stage), wordsOf.has(flow.id)),
    });
    flows.push({
      id: flow.id, source: source.id, target: target.id, points: [],
      dash: DASH[flow.flow_kind] ?? null, arrow: flow.flow_kind !== "association", label: wordsOf.get(flow.id) ?? [],
      label_full: flow.label.split(/\s+/).filter(Boolean).join(" "), label_box: null, label_anchor: "middle", label_x: 0, label_y: 0,
    });
  }
  const separated = separate(routed, content.connection_routing ?? "merge");
  for (const flow of flows) flow.points = separated.get(flow.id) as [number, number][];
  const drawn: Layout = {
    width, height: y, stages, lanes, lines,
    steps: boxes.map((box) => ({
      id: box.id, x: box.x, y: box.y, width: box.width, height: box.height, lines: box.lines, marker_lines: box.marker_lines,
    })),
    flows,
  };
  const taken = new Taken(obstacles(drawn));
  // The words with the fewest free places choose first, or the connections in their order; the order that leaves fewest
  // words badly placed is kept (the first of equals).
  const worded = flows.filter((flow) => flow.label.length > 0);
  const constrained = worded.map((flow, index) => ({ flow, index, free: freePlaces(flow.points, flow.label, taken) }))
    .sort((a, b) => a.free - b.free || a.index - b.index).map(({ flow }) => flow);
  const runs = [placeAll(constrained, taken), placeAll(worded, taken)];
  const lower = (a: number[], b: number[]) => {
    const at = a.findIndex((value, index) => value !== b[index]);
    return at >= 0 && a[at] < b[at];
  };
  const { places } = lower(runs[1].cost, runs[0].cost) ? runs[1] : runs[0];
  for (const flow of worded) {
    const [[x0, y0, x1, y1], anchor, anchorX] = places.get(flow.id) as Candidate;
    flow.label_box = { x: x0, y: y0, width: x1 - x0, height: y1 - y0 };
    flow.label_anchor = anchor;
    flow.label_x = anchorX;
    flow.label_y = y0;
  }
  return drawn;
}

/** The input of `layout` for a resolved content: the lanes (pools are not rows), areas, stages, top-level steps and their connections. */
export function blueprintContent(
  content: import("./types").WorkflowContent, words: ReadonlyMap<string, string> = new Map(), lineNames: LineNames = "header",
): LayoutContent {
  const top = content.steps.filter((s) => s.parent_step_id === null);
  const shown = new Set(top.map((s) => s.id));
  const children = new Map<string, number>();
  for (const step of content.steps) {
    if (step.parent_step_id !== null) children.set(step.parent_step_id, (children.get(step.parent_step_id) ?? 0) + 1);
  }
  return {
    line_names: lineNames,
    connection_routing: content.connection_routing,
    areas: content.areas.map((a) => ({ id: a.id, name: a.name, line_above: a.line_above, line_label: a.line_label })),
    lanes: content.lanes.filter((l) => l.kind === "lane").map((l) => ({ id: l.id, name: words.get(l.id) ?? l.name, area_id: l.area_id })),
    stages: content.stages.map((s) => ({ id: s.id, name: s.name })),
    steps: top.map((s) => ({
      id: s.id, name: s.name, lane_id: s.effective_lane_id, stage_id: s.effective_stage_id, children: children.get(s.id) ?? 0,
    })),
    flows: [
      ...content.flows.filter((f) => shown.has(f.source_step_id) && shown.has(f.target_step_id))
        .map((f) => ({ id: f.id, source_step_id: f.source_step_id, target_step_id: f.target_step_id, flow_kind: f.flow_kind, label: f.label })),
      ...content.implied_flows.filter((f) => shown.has(f.source_step_id) && shown.has(f.target_step_id)).map((f) => ({
        id: `implied-${f.source_step_id}-${f.target_step_id}`, source_step_id: f.source_step_id,
        target_step_id: f.target_step_id, flow_kind: f.flow_kind, label: "",
      })),
    ],
  };
}
