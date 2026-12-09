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
 * - A connection between neighbouring steps of one stage runs straight; one that would cross another step of that stage
 *   runs beside the column instead.
 *
 * Dependencies: `bpmnShapes.wrapLabel`.
 */
import { wrapLabel } from "./bpmnShapes";
import type { FlowKind } from "./types";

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

const DASH: Partial<Record<FlowKind, string>> = { message: "6 4", association: "2 3", failure: "4 2" };
export interface LayoutContent {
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

export interface Layout {
  width: number;
  height: number;
  stages: { id: string; x: number; width: number; lines: string[] }[];
  lanes: { id: string; y: number; height: number; lines: string[] }[];
  lines: { name: string; y: number }[];
  steps: PlacedStep[];
  flows: {
    id: string; points: [number, number][]; dash: string | null; arrow: boolean; label: string[];
    label_x: number; label_y: number;
  }[];
  off_grid: number;
}

type Box = PlacedStep & { stage: number };

const half = (value: number) => Math.floor(value / 2);

function stepBox(step: LayoutContent["steps"][number], marker: string) {
  const lines = wrapLabel(step.name, STEP_CHARS, 3);
  const markers = wrapLabel(marker, MARKER_CHARS, 2);
  let height = 2 * STEP_PAD + Math.max(1, lines.length) * TEXT_LINE;
  if (markers.length > 0) height += 4 + markers.length * MARKER_LINE;
  return { id: step.id, width: STEP_WIDTH, height, lines, marker_lines: markers };
}

/** The corners of a connection between two placed steps. `column` is the steps of the source's stage. */
function path(source: Box, target: Box, column: readonly Box[]): [number, number][] {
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
    if (!column.some((box) => box.y >= top && box.y < lower.y)) {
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

/** The middle of the segment that carries a connection's words. */
function labelPoint(points: readonly [number, number][]): [number, number] {
  const first = Math.max(0, half(points.length) - 1);
  const [[ax, ay], [bx, by]] = [points[first], points[first + 1]];
  return [half(ax + bx), half(ay + by)];
}

/**
 * @param content `lanes` and `stages` each in order, `steps` in outline order, `flows`.
 * @param markers The words that mark each step, by step id.
 */
export function layout(content: LayoutContent, markers: Readonly<Record<string, readonly string[]>>): Layout {
  const areaNumber = new Map(content.areas.map((area, number) => [area.id, number]));
  // A lane with no area comes after the last area; the sort is stable, so the lanes of one area keep their order.
  const ordered = [...content.lanes].sort(
    (a, b) => (areaNumber.get(a.area_id ?? "") ?? areaNumber.size) - (areaNumber.get(b.area_id ?? "") ?? areaNumber.size),
  );
  const laneIds = new Set(ordered.map((lane) => lane.id));
  const stageNumber = new Map(content.stages.map((stage, number) => [stage.id, number]));
  const cells = new Map<string, ReturnType<typeof stepBox>[]>();
  const cell = (laneId: string, stageId: string) => JSON.stringify([laneId, stageId]);
  let offGrid = 0;
  for (const step of content.steps) {
    if (step.lane_id === null || step.stage_id === null || !laneIds.has(step.lane_id) || !stageNumber.has(step.stage_id)) {
      offGrid += 1;
      continue;
    }
    const words = [...(markers[step.id] ?? [])];
    if (step.children) words.unshift(`${step.children} child step${step.children === 1 ? "" : "s"}`);
    const key = cell(step.lane_id, step.stage_id);
    cells.set(key, [...(cells.get(key) ?? []), stepBox(step, words.join(", "))]);
  }

  const stages = content.stages.map((stage, number) => ({
    id: stage.id, x: HEADER_WIDTH + number * CELL_WIDTH, width: CELL_WIDTH, lines: wrapLabel(stage.name, STAGE_CHARS, 2),
  }));
  const width = HEADER_WIDTH + Math.max(1, stages.length) * CELL_WIDTH;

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
      lines.push({ name, y: y + half(LINE_BAND) });
      y += LINE_BAND;
    }
  };

  for (const lane of ordered) {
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
    lanes.push({ id: lane.id, y, height, lines: name });
    y += height;
  }
  drawLines(null);

  const placed = new Map(boxes.map((box) => [box.id, box]));
  const flows: Layout["flows"] = [];
  for (const flow of content.flows) {
    const source = placed.get(flow.source_step_id);
    const target = placed.get(flow.target_step_id);
    if (!source || !target) continue;
    const points = path(source, target, boxes.filter((box) => box.stage === source.stage));
    const [labelX, labelY] = labelPoint(points);
    flows.push({
      id: flow.id, points, dash: DASH[flow.flow_kind] ?? null, arrow: flow.flow_kind !== "association",
      label: wrapLabel(flow.label, STEP_CHARS, 2), label_x: labelX, label_y: labelY,
    });
  }
  return {
    width, height: y, stages, lanes, lines,
    steps: boxes.map((box) => ({
      id: box.id, x: box.x, y: box.y, width: box.width, height: box.height, lines: box.lines, marker_lines: box.marker_lines,
    })),
    flows, off_grid: offGrid,
  };
}

/** The input of `layout` for a resolved content: the lanes (pools are not rows), areas, stages, top-level steps and their connections. */
export function blueprintContent(content: import("./types").WorkflowContent, words: ReadonlyMap<string, string> = new Map()): LayoutContent {
  const top = content.steps.filter((s) => s.parent_step_id === null);
  const shown = new Set(top.map((s) => s.id));
  const children = new Map<string, number>();
  for (const step of content.steps) {
    if (step.parent_step_id !== null) children.set(step.parent_step_id, (children.get(step.parent_step_id) ?? 0) + 1);
  }
  return {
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
