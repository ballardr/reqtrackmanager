/**
 * Module: modules/workflow_capture/bpmnShapes
 *
 * The BPMN 2.0 notation as data for the shared graph canvas: pools, lanes, each element's shape as SVG markup with its
 * label as wrapped lines, and each connection's line style.
 *
 * Responsibilities: `canvasNodes` and `canvasEdges` from the editor's model; `shapeSvg`, `wrapLabel` and `labelPlace`.
 *
 * Design decisions:
 * - The server draws the same shapes and wraps labels the same way for downloads and reports
 *   (`backend/app/modules/workflow_capture/bpmn_shapes.py`); `bpmnDrawingCases.json` holds the cases both are tested
 *   against, so a change is made in both.
 * - Every element is a marker node, so the canvas draws the notation and no box of its own; a pool or lane is a canvas
 *   container.
 * - An element is a child of its pool, not of its lane, so it can be dragged between lanes and not out of its pool.
 * - An activity or note is labelled inside; an event, gateway or data object below, and no line is attached to the side
 *   its label is on.
 * - The canvas cuts and wraps nothing in a marker's label, so it is wrapped here and long text ends with an ellipsis; the
 *   whole name is the element's accessible name and is in the selection panel.
 * - One neutral slate with at least 3:1 contrast on the light and dark canvas, because an image drawn from a data URI
 *   cannot read the page's colour tokens.
 *
 * Dependencies: `components/GraphCanvas` types and `components/graphAttachPoints`.
 */
import type { GraphCanvasEdge, GraphCanvasNode, GraphMarkerText } from "../../components/GraphCanvas";
import { SIDE_POINTS } from "../../components/graphAttachPoints";
import {
  ACTIVITY_TYPES, endTitle, nodeTitle, otherTitle, poolOf, type BpmnContainer, type BpmnModel, type BpmnNode, type BpmnOther,
  type BpmnStepType,
} from "./bpmnModel";
import { minimumSize } from "./bpmnPools";
import { LANE_KIND_LABEL, STEP_TYPE_LABEL } from "./types";

const INK = "#64748b";
/** The width of one character and the height of one line of a label, in canvas units. */
const CHAR_WIDTH = 5.8;
const LINE_HEIGHT = 12;
/** The width and the most lines of a label drawn below a shape. */
const BELOW_WIDTH = 110;
const BELOW_LINES = 3;

/** A number with at most two decimals and no trailing zeros. */
const n = (value: number): string => String(Math.floor(value * 100 + 0.5) / 100);

/**
 * Wraps text between words to lines of at most `perLine` characters, splitting a longer word. Text that does not fit in
 * `lines` lines ends with an ellipsis. A character outside the basic plane counts as one and is never split.
 */
export function wrapLabel(text: string, perLine: number, lines: number): string[] {
  const width = Math.max(1, perLine);
  const out: string[][] = [];
  let current: string[] = [];
  for (const raw of text.split(/\s+/).filter(Boolean)) {
    let word = Array.from(raw);
    const joined = current.length ? [...current, " ", ...word] : word;
    if (joined.length <= width) {
      current = joined;
      continue;
    }
    if (current.length) out.push(current);
    while (word.length > width) {
      out.push(word.slice(0, width));
      word = word.slice(width);
    }
    current = word;
  }
  if (current.length) out.push(current);
  if (out.length <= lines) return out.map((line) => line.join(""));
  const kept = out.slice(0, Math.max(1, lines)).map((line) => line.join(""));
  kept[kept.length - 1] = `${Array.from(kept[kept.length - 1]).slice(0, Math.max(0, width - 1)).join("")}…`;
  return kept;
}

const stroke = (width = 2) => `fill="none" stroke="${INK}" stroke-width="${n(width)}" stroke-linejoin="round" stroke-linecap="round"`;

const envelope = (filled: boolean) => (filled
  ? `<rect x="6" y="8" width="15" height="10" fill="${INK}"/><path d="M6 8.5l7.5 5.5 7.5-5.5" fill="none" stroke="#fff" stroke-width="1.2"/>`
  : `<rect x="6" y="8" width="15" height="10" ${stroke(1.5)}/><path d="M6 8l7.5 6 7.5-6" ${stroke(1.5)}/>`);

/** The small sign of an activity's type, drawn in its top left corner. */
const TASK_SIGN: Partial<Record<BpmnStepType, string>> = {
  user_task: `<circle cx="13" cy="10" r="3.5" ${stroke(1.5)}/><path d="M6 21c0-4 3-6 7-6s7 2 7 6z" ${stroke(1.5)}/>`,
  service_task: `<circle cx="13" cy="13" r="6" fill="none" stroke="${INK}" stroke-width="3" stroke-dasharray="2.4 2.3"/><circle cx="13" cy="13" r="3.5" ${stroke(1.5)}/>`,
  manual_task: `<path d="M6 11h5l3-3h2l-1 3h6v2.5h-6v2h5v2.5h-5v2H8l-2-3z" ${stroke(1.5)}/>`,
  send_task: envelope(true),
  receive_task: envelope(false),
  script_task: `<path d="M9 7h11c-4 3-4 5-2 7s2 4-2 7H6c4-3 4-5 2-7s-2-4 1-7z" ${stroke(1.5)}/><path d="M10 11h6M11 14h6M10 17h6" ${stroke(1)}/>`,
  business_rule_task: `<rect x="6" y="8" width="16" height="12" ${stroke(1.5)}/><path d="M6 12h16M6 16h16M11 12v8" ${stroke(1)}/>`,
};

function activityBody(type: BpmnStepType, w: number, h: number): string {
  const line = type === "call_activity" ? 4 : 2;
  const cx = w / 2;
  let body = `<rect x="${n(line / 2)}" y="${n(line / 2)}" width="${n(w - line)}" height="${n(h - line)}" rx="10" ${stroke(line)}/>${TASK_SIGN[type] ?? ""}`;
  if (type === "transaction") body += `<rect x="5" y="5" width="${n(w - 10)}" height="${n(h - 10)}" rx="7" ${stroke(1.5)}/>`;
  if (type === "sub_process" || type === "call_activity" || type === "transaction") {
    body += `<rect x="${n(cx - 7)}" y="${n(h - 17)}" width="14" height="14" ${stroke(1.5)}/><path d="M${n(cx - 4)} ${n(h - 10)}h8M${n(cx)} ${n(h - 14)}v8" ${stroke(1.5)}/>`;
  }
  if (type === "adhoc_sub_process") body += `<path d="M${n(cx - 8)} ${n(h - 9)}q4-6 8 0t8 0" ${stroke(2)}/>`;
  return body;
}

function shapeBody(type: BpmnStepType, w: number, h: number): string {
  const cx = w / 2;
  const cy = h / 2;
  const radius = Math.min(w, h) / 2;
  const d = Math.min(w, h) * 0.18;
  const circle = (r: number, line: number) => `<circle cx="${n(cx)}" cy="${n(cy)}" r="${n(r)}" ${stroke(line)}/>`;
  const diamond = `<polygon points="${n(cx)},1 ${n(w - 1)},${n(cy)} ${n(cx)},${n(h - 1)} 1,${n(cy)}" ${stroke()}/>`;
  const upright = `M${n(cx - d * 1.4)} ${n(cy)}h${n(d * 2.8)}M${n(cx)} ${n(cy - d * 1.4)}v${n(d * 2.8)}`;
  const crossed = (e: number) => `M${n(cx - e)} ${n(cy - e)}L${n(cx + e)} ${n(cy + e)}M${n(cx + e)} ${n(cy - e)}L${n(cx - e)} ${n(cy + e)}`;
  if (ACTIVITY_TYPES.includes(type)) return activityBody(type, w, h);
  if (type === "start_event") return circle(radius - 1.5, 2);
  if (type === "intermediate_event") return circle(radius - 1, 1.5) + circle(radius - 4, 1.5);
  if (type === "end_event") return circle(radius - 2.5, 4);
  if (type === "exclusive_gateway") return `${diamond}<path d="${crossed(d)}" ${stroke(3)}/>`;
  if (type === "parallel_gateway") return `${diamond}<path d="${upright}" ${stroke(3)}/>`;
  if (type === "inclusive_gateway") return diamond + circle(d * 1.2, 2.5);
  if (type === "event_based_gateway") {
    const points = [0, 1, 2, 3, 4]
      .map((i) => `${n(cx + d * Math.sin((i * 2 * Math.PI) / 5))},${n(cy - d * Math.cos((i * 2 * Math.PI) / 5))}`)
      .join(" ");
    return `${diamond}${circle(d * 1.7, 1)}${circle(d * 1.35, 1)}<polygon points="${points}" ${stroke(1.2)}/>`;
  }
  if (type === "complex_gateway") return `${diamond}<path d="${upright}${crossed(d * 0.9)}" ${stroke(2)}/>`;
  if (type === "data_object") {
    const fold = Math.min(w, h) * 0.3;
    return `<path d="M1 1H${n(w - fold)}L${n(w - 1)} ${n(fold)}V${n(h - 1)}H1Z" ${stroke(1.5)}/><path d="M${n(w - fold)} 1V${n(fold)}H${n(w - 1)}" ${stroke(1.5)}/>`;
  }
  return `<path d="M14 1H1V${n(h - 1)}H14" ${stroke(1.5)}/>`;
}

const svgOf = (w: number, h: number, body: string) =>
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${n(w)} ${n(h)}" width="${n(w)}" height="${n(h)}">${body}</svg>`;

/** @returns The SVG of one element at its size. */
export function shapeSvg(type: BpmnStepType, width: number, height: number): string {
  const w = Math.max(10, width);
  const h = Math.max(10, height);
  return svgOf(w, h, shapeBody(type, w, h));
}

/** @returns The SVG of an error boundary event: a filled double circle with the outline of a flash. */
export function errorBoundarySvg(width: number, height: number): string {
  const w = Math.max(10, width);
  const h = Math.max(10, height);
  const cx = w / 2;
  const cy = h / 2;
  const radius = Math.min(w, h) / 2;
  const d = Math.min(w, h) * 0.18;
  const corners = [[-1.3, 1.4], [-0.4, -1.3], [0.4, 0.3], [1.3, -1.4], [0.4, 1.3], [-0.4, -0.3]];
  const flash = corners.map(([x, y]) => `${n(cx + d * x)} ${n(cy + d * y)}`).join("L");
  return svgOf(w, h, (
    `<circle cx="${n(cx)}" cy="${n(cy)}" r="${n(radius - 1)}" fill="#ffffff" stroke="${INK}" stroke-width="1.5"/>`
    + `<circle cx="${n(cx)}" cy="${n(cy)}" r="${n(radius - 4)}" ${stroke(1.5)}/><path d="M${flash}Z" ${stroke(1.2)}/>`
  ));
}

/** An error boundary event as a node: it starts further failure paths and stays on its activity. */
function boundaryNode(model: BpmnModel, other: BpmnOther): GraphCanvasNode {
  return {
    id: other.id,
    label: `Error boundary event: ${endTitle(model, other.id)}`,
    x: other.x,
    y: other.y,
    width: other.width,
    height: other.height,
    marker: true,
    symbolSvg: errorBoundarySvg(other.width, other.height),
    markerText: other.name ? { lines: wrapLabel(other.name, Math.floor(BELOW_WIDTH / CHAR_WIDTH), 1), onFill: false } : undefined,
    movable: false,
    parentId: other.container ?? undefined,
  };
}

/** The grey dashed box of an element that is not a step. */
function otherSvg(width: number, height: number): string {
  const w = Math.max(10, width);
  const h = Math.max(10, height);
  return svgOf(w, h, `<rect x="0.5" y="0.5" width="${n(w - 1)}" height="${n(h - 1)}" fill="#e2e8f0" fill-opacity="0.35" stroke="${INK}" stroke-dasharray="4 3"/>`);
}

/** The lines of an element's label, and their block when it is not the element's middle. No name, no lines. */
export function labelPlace(
  type: BpmnStepType, name: string, width: number, height: number,
): { lines: string[]; block: NonNullable<GraphMarkerText["block"]> | null } {
  if (!name) return { lines: [], block: null };
  const inside = Math.floor((width - 12) / CHAR_WIDTH);
  if (ACTIVITY_TYPES.includes(type)) {
    return { lines: wrapLabel(name, inside, Math.max(1, Math.floor((height - 40) / LINE_HEIGHT))), block: null };
  }
  if (type === "annotation") {
    const lines = wrapLabel(name, inside, Math.max(1, Math.floor((height - 8) / LINE_HEIGHT)));
    return { lines, block: { x: 8, y: 4, width: width - 10, height: height - 8, align: "left" } };
  }
  const lines = wrapLabel(name, Math.floor(BELOW_WIDTH / CHAR_WIDTH), BELOW_LINES);
  return {
    lines,
    block: { x: (width - BELOW_WIDTH) / 2, y: height + 2, width: BELOW_WIDTH, height: lines.length * LINE_HEIGHT, align: "center" },
  };
}

function markerText(node: BpmnNode): GraphMarkerText | undefined {
  const { lines, block } = labelPlace(node.type, node.name, node.width, node.height);
  if (lines.length === 0) return undefined;
  return block ? { lines, onFill: false, block } : { lines, onFill: false };
}

const BELOW_LABELLED = (node: BpmnNode) => !ACTIVITY_TYPES.includes(node.type) && node.type !== "annotation" && node.name !== "";

function containerNode(model: BpmnModel, container: BpmnContainer, label: string): GraphCanvasNode {
  const least = minimumSize(model, container.id);
  const lane = container.kind === "lane";
  return {
    id: container.id,
    label,
    x: container.x,
    y: container.y,
    width: container.width,
    height: container.height,
    minWidth: least.width,
    minHeight: least.height,
    container: true,
    titleSide: container.horizontal ? "left" : "top",
    titleRule: !lane,
    // A lane moves only with its pool.
    movable: !lane,
    resizable: true,
    // A connection reaches a pool, never a lane.
    connectable: !lane,
    parentId: lane ? container.parent ?? undefined : undefined,
  };
}

function elementNode(model: BpmnModel, node: BpmnNode): GraphCanvasNode {
  const type = STEP_TYPE_LABEL[node.type];
  return {
    id: node.id,
    // The accessible name says what the element is as well as what it is called.
    label: node.name && node.name !== type ? `${nodeTitle(node)} (${type})` : nodeTitle(node),
    x: node.x,
    y: node.y,
    width: node.width,
    height: node.height,
    marker: true,
    symbolSvg: shapeSvg(node.type, node.width, node.height),
    markerText: markerText(node),
    attachPoints: BELOW_LABELLED(node) ? SIDE_POINTS.filter((point) => point !== "bottom") : SIDE_POINTS,
    parentId: poolOf(model, node.id) ?? undefined,
  };
}

function otherNode(other: BpmnOther): GraphCanvasNode {
  const title = otherTitle(other.tag, other.name);
  const kind = otherTitle(other.tag, "");
  return {
    id: other.id,
    label: `${title === kind ? title : `${title} (${kind})`}, not a step`,
    x: other.x,
    y: other.y,
    width: other.width,
    height: other.height,
    marker: true,
    symbolSvg: otherSvg(other.width, other.height),
    markerText: { lines: wrapLabel(title, Math.floor(Math.max(other.width, 40) / CHAR_WIDTH), 2), onFill: false },
    movable: !other.attachedTo,
    parentId: other.container ?? undefined,
  };
}

/**
 * @param labelOf The words written on a pool or lane; its name where omitted.
 * @returns Pools and lanes first, then the steps, then what is not a step.
 */
export function canvasNodes(model: BpmnModel, labelOf: (container: BpmnContainer) => string = (c) => c.name): GraphCanvasNode[] {
  return [
    ...model.containers.map((c) => containerNode(model, c, labelOf(c))),
    ...model.nodes.map((node) => elementNode(model, node)),
    ...model.others.map((other) => (other.error ? boundaryNode(model, other) : otherNode(other))),
  ];
}

/** What a pool or lane is called where it is chosen: its kind and name, a lane with its pool. */
export function containerTitle(model: BpmnModel, container: BpmnContainer): string {
  const pool = container.kind === "lane" ? model.containers.find((c) => c.id === container.pool) : undefined;
  return `${pool ? `${pool.name} / ` : ""}${container.name} (${LANE_KIND_LABEL[container.kind]})`;
}

export function canvasEdges(model: BpmnModel): GraphCanvasEdge[] {
  const types = new Map(model.nodes.map((node) => [node.id, node.type]));
  return model.edges.map((edge) => {
    const data = types.get(edge.source) === "data_object" || types.get(edge.target) === "data_object";
    return {
      id: edge.id,
      source: edge.source,
      target: edge.target,
      label: edge.label || undefined,
      color: INK,
      dashPattern: edge.kind === "message" ? "6 4" : edge.kind === "association" ? "2 3" : undefined,
      // A data association shows which way the data goes; an annotation's association has no direction.
      direction: edge.kind !== "association" || data ? "forward" : "none",
      startDecoration: edge.kind === "message" ? "circle" : undefined,
      endDecoration: edge.kind === "message" ? "open-arrow" : undefined,
      sourceAt: edge.points[0],
      targetAt: edge.points[edge.points.length - 1],
      points: edge.points.slice(1, -1),
    };
  });
}
