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
 * - All three lines are always drawn, each above the first lane of its area or of an area below it.
 * - A connection between neighbouring steps of one stage runs straight; one that would cross another step of that stage
 *   runs beside the column instead.
 *
 * Dependencies: `bpmnShapes.wrapLabel`.
 */
import { wrapLabel } from "./bpmnShapes";
import type { BlueprintArea, FlowKind } from "./types";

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
const AREAS: readonly BlueprintArea[] = [
  "physical_evidence", "customer_actions", "frontstage_actions", "backstage_actions", "support_processes",
];
const LINES: readonly [BlueprintArea, string][] = [
  ["frontstage_actions", "Line of interaction"],
  ["backstage_actions", "Line of visibility"],
  ["support_processes", "Line of internal interaction"],
];

export interface LayoutContent {
  lanes: { id: string; name: string; area: BlueprintArea }[];
  stages: { id: string; name: string }[];
  steps: { id: string; name: string; lane_id: string | null; stage_id: string | null }[];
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
  const laneIds = new Set(content.lanes.map((lane) => lane.id));
  const stageNumber = new Map(content.stages.map((stage, number) => [stage.id, number]));
  const cells = new Map<string, ReturnType<typeof stepBox>[]>();
  const cell = (laneId: string, stageId: string) => JSON.stringify([laneId, stageId]);
  let offGrid = 0;
  for (const step of content.steps) {
    if (step.lane_id === null || step.stage_id === null || !laneIds.has(step.lane_id) || !stageNumber.has(step.stage_id)) {
      offGrid += 1;
      continue;
    }
    const key = cell(step.lane_id, step.stage_id);
    cells.set(key, [...(cells.get(key) ?? []), stepBox(step, (markers[step.id] ?? []).join(", "))]);
  }

  const stages = content.stages.map((stage, number) => ({
    id: stage.id, x: HEADER_WIDTH + number * CELL_WIDTH, width: CELL_WIDTH, lines: wrapLabel(stage.name, STAGE_CHARS, 2),
  }));
  const width = HEADER_WIDTH + Math.max(1, stages.length) * CELL_WIDTH;

  const lanes: Layout["lanes"] = [];
  const lines: Layout["lines"] = [];
  const boxes: Box[] = [];
  const waiting = [...LINES];
  let y = STAGE_HEIGHT;

  /** Draws each line that belongs above a lane of `area`, or every line left when `area` is `null`. */
  const drawLines = (area: BlueprintArea | null) => {
    while (waiting.length > 0 && (area === null || AREAS.indexOf(area) >= AREAS.indexOf(waiting[0][0]))) {
      const [, name] = waiting.shift() as [BlueprintArea, string];
      lines.push({ name, y: y + half(LINE_BAND) });
      y += LINE_BAND;
    }
  };

  for (const lane of content.lanes) {
    drawLines(lane.area);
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
