/**
 * Module: modules/workflow_capture/bpmnShapes
 *
 * The BPMN 2.0 notation as data for the shared graph canvas: each element's shape as SVG markup, its label as wrapped
 * lines, and each connection's line style.
 *
 * Responsibilities: `canvasNodes` and `canvasEdges` from the editor's model.
 *
 * Design decisions:
 * - Every element is a marker node, so the canvas draws the notation and no box of its own.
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
import { ACTIVITY_TYPES, nodeTitle, type BpmnModel, type BpmnNode, type BpmnStepType } from "./bpmnModel";
import { STEP_TYPE_LABEL } from "./types";

const INK = "#64748b";
/** The width of one character and the height of one line of a marker's label, in canvas units. */
const CHAR_WIDTH = 5.8;
const LINE_HEIGHT = 12;
/** The width and the most lines of a label drawn below a shape. */
const BELOW_WIDTH = 110;
const BELOW_LINES = 3;

/**
 * Wraps text between words to lines of at most `perLine` characters, splitting a longer word. Text that does not fit in
 * `lines` lines ends with an ellipsis.
 */
export function wrapLabel(text: string, perLine: number, lines: number): string[] {
  const width = Math.max(1, perLine);
  const out: string[] = [];
  let current = "";
  for (let word of text.split(/\s+/).filter(Boolean)) {
    const joined = current ? `${current} ${word}` : word;
    if (joined.length <= width) {
      current = joined;
      continue;
    }
    if (current) out.push(current);
    while (word.length > width) {
      out.push(word.slice(0, width));
      word = word.slice(width);
    }
    current = word;
  }
  if (current) out.push(current);
  if (out.length <= lines) return out;
  const kept = out.slice(0, Math.max(1, lines));
  const last = kept[kept.length - 1];
  kept[kept.length - 1] = `${last.slice(0, Math.max(0, width - 1))}…`;
  return kept;
}

const stroke = (width = 2) => `fill="none" stroke="${INK}" stroke-width="${width}" stroke-linejoin="round" stroke-linecap="round"`;

/** The small sign of an activity's type, drawn in its top left corner. */
const TASK_SIGN: Partial<Record<BpmnStepType, string>> = {
  user_task: `<circle cx="13" cy="10" r="3.5" ${stroke(1.5)}/><path d="M6 21c0-4 3-6 7-6s7 2 7 6z" ${stroke(1.5)}/>`,
  service_task: `<circle cx="13" cy="13" r="6" fill="none" stroke="${INK}" stroke-width="3" stroke-dasharray="2.4 2.3"/><circle cx="13" cy="13" r="3.5" ${stroke(1.5)}/>`,
  manual_task: `<path d="M6 11h5l3-3h2l-1 3h6v2.5h-6v2h5v2.5h-5v2H8l-2-3z" ${stroke(1.5)}/>`,
  send_task: `<rect x="6" y="8" width="15" height="10" fill="${INK}"/><path d="M6 8.5l7.5 5.5 7.5-5.5" fill="none" stroke="#fff" stroke-width="1.2"/>`,
  receive_task: `<rect x="6" y="8" width="15" height="10" ${stroke(1.5)}/><path d="M6 8l7.5 6 7.5-6" ${stroke(1.5)}/>`,
};

/** @returns The SVG of one element at its size. */
export function shapeSvg(type: BpmnStepType, width: number, height: number): string {
  const w = Math.max(10, width);
  const h = Math.max(10, height);
  const cx = w / 2;
  const cy = h / 2;
  const open = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}">`;
  const circle = (r: number, line: number) => `<circle cx="${cx}" cy="${cy}" r="${r}" ${stroke(line)}/>`;
  const radius = Math.min(w, h) / 2;
  const diamond = `<polygon points="${cx},1 ${w - 1},${cy} ${cx},${h - 1} 1,${cy}" ${stroke()}/>`;
  const d = Math.min(w, h) * 0.18;
  let body: string;
  if (ACTIVITY_TYPES.includes(type)) {
    const line = type === "call_activity" ? 4 : 2;
    body = `<rect x="${line / 2}" y="${line / 2}" width="${w - line}" height="${h - line}" rx="10" ${stroke(line)}/>${TASK_SIGN[type] ?? ""}`;
    if (type === "sub_process" || type === "call_activity") {
      body += `<rect x="${cx - 7}" y="${h - 17}" width="14" height="14" ${stroke(1.5)}/><path d="M${cx - 4} ${h - 10}h8M${cx} ${h - 14}v8" ${stroke(1.5)}/>`;
    }
  } else if (type === "start_event") {
    body = circle(radius - 1.5, 2);
  } else if (type === "intermediate_event") {
    body = circle(radius - 1, 1.5) + circle(radius - 4, 1.5);
  } else if (type === "end_event") {
    body = circle(radius - 2.5, 4);
  } else if (type === "exclusive_gateway") {
    body = `${diamond}<path d="M${cx - d} ${cy - d}L${cx + d} ${cy + d}M${cx + d} ${cy - d}L${cx - d} ${cy + d}" ${stroke(3)}/>`;
  } else if (type === "parallel_gateway") {
    body = `${diamond}<path d="M${cx - d * 1.4} ${cy}h${d * 2.8}M${cx} ${cy - d * 1.4}v${d * 2.8}" ${stroke(3)}/>`;
  } else if (type === "inclusive_gateway") {
    body = diamond + circle(d * 1.2, 2.5);
  } else if (type === "data_object") {
    const fold = Math.min(w, h) * 0.3;
    body = `<path d="M1 1H${w - fold}L${w - 1} ${fold}V${h - 1}H1Z" ${stroke(1.5)}/><path d="M${w - fold} 1V${fold}H${w - 1}" ${stroke(1.5)}/>`;
  } else {
    body = `<path d="M14 1H1V${h - 1}H14" ${stroke(1.5)}/>`;
  }
  return `${open}${body}</svg>`;
}

/** Where an element's label goes and what it says. */
function labelOf(node: BpmnNode): GraphMarkerText | undefined {
  if (!node.name) return undefined;
  const { width, height } = node;
  if (ACTIVITY_TYPES.includes(node.type)) {
    const lines = wrapLabel(node.name, Math.floor((width - 12) / CHAR_WIDTH), Math.max(1, Math.floor((height - 40) / LINE_HEIGHT)));
    return { lines, onFill: false };
  }
  if (node.type === "annotation") {
    const lines = wrapLabel(node.name, Math.floor((width - 12) / CHAR_WIDTH), Math.max(1, Math.floor((height - 8) / LINE_HEIGHT)));
    return { lines, onFill: false, block: { x: 8, y: 4, width: width - 10, height: height - 8, align: "left" } };
  }
  const lines = wrapLabel(node.name, Math.floor(BELOW_WIDTH / CHAR_WIDTH), BELOW_LINES);
  return {
    lines, onFill: false,
    block: { x: (width - BELOW_WIDTH) / 2, y: height + 2, width: BELOW_WIDTH, height: lines.length * LINE_HEIGHT, align: "center" },
  };
}

const BELOW_LABELLED = (node: BpmnNode) => !ACTIVITY_TYPES.includes(node.type) && node.type !== "annotation" && node.name !== "";

export function canvasNodes(model: BpmnModel): GraphCanvasNode[] {
  return model.nodes.map((node) => ({
    id: node.id,
    // The accessible name says what the element is as well as what it is called.
    label: node.name && node.name !== STEP_TYPE_LABEL[node.type] ? `${nodeTitle(node)} (${STEP_TYPE_LABEL[node.type]})` : nodeTitle(node),
    x: node.x,
    y: node.y,
    width: node.width,
    height: node.height,
    marker: true,
    symbolSvg: shapeSvg(node.type, node.width, node.height),
    markerText: labelOf(node),
    attachPoints: BELOW_LABELLED(node) ? SIDE_POINTS.filter((point) => point !== "bottom") : SIDE_POINTS,
  }));
}

export function canvasEdges(model: BpmnModel): GraphCanvasEdge[] {
  const types = new Map(model.nodes.map((n) => [n.id, n.type]));
  return model.edges.map((edge) => {
    const data = types.get(edge.source) === "data_object" || types.get(edge.target) === "data_object";
    return {
      id: edge.id,
      source: edge.source,
      target: edge.target,
      label: edge.label || undefined,
      color: INK,
      dashed: edge.kind === "association",
      // A data association shows which way the data goes; an annotation's association has no direction.
      direction: edge.kind === "sequence" || data ? "forward" : "none",
      points: edge.points,
    };
  });
}
