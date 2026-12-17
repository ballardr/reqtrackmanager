/**
 * Module: modules/workflow_capture/bpmnShapes
 *
 * The BPMN 2.0 notation as data for the shared graph canvas: each element's shape as SVG markup with its label as wrapped
 * lines.
 *
 * Responsibilities: `shapeSvg`, `errorBoundarySvg`, `wrapLabel` and `labelPlace`.
 *
 * Design decisions:
 * - The server draws the same shapes and wraps labels the same way for downloads and reports
 *   (`backend/app/modules/workflow_capture/bpmn_shapes.py`); `bpmnDrawingCases.json` holds the cases both are tested
 *   against, so a change is made in both.
 * - An activity's text keeps `ACTIVITY_TEXT_INSET` clear of its left and right edges, so it never meets a boundary event.
 * - The canvas cuts and wraps nothing in a marker's label, so it is wrapped here and long text ends with an ellipsis; the
 *   whole name is the element's accessible name and is in the selection panel.
 * - One neutral slate with at least 3:1 contrast on the light and dark canvas, because an image drawn from a data URI
 *   cannot read the page's colour tokens.
 *
 * Dependencies: `components/GraphCanvas` types, `bpmnNotation`.
 */
import type { GraphMarkerText } from "../../components/GraphCanvas";
import { BOUNDARY_CLEARANCE, BOUNDARY_SIZE, isDrawnActivity } from "./bpmnNotation";
import type { DrawnType } from "./outline";
import type { BoundarySymbol, EventTrigger } from "./types";

const INK = "#64748b";
/** The width of one character and the height of one line of a label, in canvas units. */
const CHAR_WIDTH = 5.8;
export const LINE_HEIGHT = 12;
/** The width and the most lines of a label drawn below a shape. */
const BELOW_WIDTH = 110;
const BELOW_LINES = 3;
/** Space an activity's text keeps from its left and right edges, so it never meets a boundary event on either. */
export const ACTIVITY_TEXT_INSET = Math.floor(BOUNDARY_SIZE.width / 2) + BOUNDARY_CLEARANCE;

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
const TASK_SIGN: Partial<Record<DrawnType, string>> = {
  user_task: `<circle cx="13" cy="10" r="3.5" ${stroke(1.5)}/><path d="M6 21c0-4 3-6 7-6s7 2 7 6z" ${stroke(1.5)}/>`,
  service_task: `<circle cx="13" cy="13" r="6" fill="none" stroke="${INK}" stroke-width="3" stroke-dasharray="2.4 2.3"/><circle cx="13" cy="13" r="3.5" ${stroke(1.5)}/>`,
  manual_task: `<path d="M6 11h5l3-3h2l-1 3h6v2.5h-6v2h5v2.5h-5v2H8l-2-3z" ${stroke(1.5)}/>`,
  send_task: envelope(true),
  receive_task: envelope(false),
  script_task: `<path d="M9 7h11c-4 3-4 5-2 7s2 4-2 7H6c4-3 4-5 2-7s-2-4 1-7z" ${stroke(1.5)}/><path d="M10 11h6M11 14h6M10 17h6" ${stroke(1)}/>`,
  business_rule_task: `<rect x="6" y="8" width="16" height="12" ${stroke(1.5)}/><path d="M6 12h16M6 16h16M11 12v8" ${stroke(1)}/>`,
};

function activityBody(type: DrawnType, w: number, h: number): string {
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

/**
 * The marker inside an event's rings for what it waits for: an envelope (`message`, filled when the event ends the flow, which
 * sends it), a clock (`timer`) or a page of lines (`condition`); nothing for `none`.
 */
function triggerMark(trigger: EventTrigger, cx: number, cy: number, m: number, throwing: boolean): string {
  if (trigger === "message") {
    const top = cy - m * 0.68;
    const bottom = cy + m * 0.68;
    if (throwing) {
      return `<rect x="${n(cx - m)}" y="${n(top)}" width="${n(m * 2)}" height="${n(bottom - top)}" fill="${INK}"/>`
        + `<path d="M${n(cx - m)} ${n(top + 0.5)}L${n(cx)} ${n(cy + m * 0.1)}L${n(cx + m)} ${n(top + 0.5)}" fill="none" stroke="#fff" stroke-width="1.2"/>`;
    }
    return `<rect x="${n(cx - m)}" y="${n(top)}" width="${n(m * 2)}" height="${n(bottom - top)}" ${stroke(1.2)}/>`
      + `<path d="M${n(cx - m)} ${n(top)}L${n(cx)} ${n(cy + m * 0.15)}L${n(cx + m)} ${n(top)}" ${stroke(1.2)}/>`;
  }
  if (trigger === "timer") {
    return `<circle cx="${n(cx)}" cy="${n(cy)}" r="${n(m * 1.05)}" ${stroke(1.2)}/>`
      + `<path d="M${n(cx)} ${n(cy - m * 0.75)}V${n(cy)}L${n(cx + m * 0.55)} ${n(cy + m * 0.3)}" ${stroke(1.2)}/>`;
  }
  if (trigger === "condition") {
    return `<rect x="${n(cx - m * 0.75)}" y="${n(cy - m)}" width="${n(m * 1.5)}" height="${n(m * 2)}" ${stroke(1.2)}/>`
      + `<path d="M${n(cx - m * 0.4)} ${n(cy - m * 0.5)}h${n(m * 0.8)}M${n(cx - m * 0.4)} ${n(cy)}h${n(m * 0.8)}M${n(cx - m * 0.4)} ${n(cy + m * 0.5)}h${n(m * 0.8)}" ${stroke(1)}/>`;
  }
  return "";
}

function shapeBody(type: DrawnType, w: number, h: number, trigger: EventTrigger = "none"): string {
  const cx = w / 2;
  const cy = h / 2;
  const radius = Math.min(w, h) / 2;
  const d = Math.min(w, h) * 0.18;
  const circle = (r: number, line: number) => `<circle cx="${n(cx)}" cy="${n(cy)}" r="${n(r)}" ${stroke(line)}/>`;
  const diamond = `<polygon points="${n(cx)},1 ${n(w - 1)},${n(cy)} ${n(cx)},${n(h - 1)} 1,${n(cy)}" ${stroke()}/>`;
  const upright = `M${n(cx - d * 1.4)} ${n(cy)}h${n(d * 2.8)}M${n(cx)} ${n(cy - d * 1.4)}v${n(d * 2.8)}`;
  const crossed = (e: number) => `M${n(cx - e)} ${n(cy - e)}L${n(cx + e)} ${n(cy + e)}M${n(cx + e)} ${n(cy - e)}L${n(cx - e)} ${n(cy + e)}`;
  if (isDrawnActivity(type)) return activityBody(type, w, h);
  const mark = Math.min(w, h) * 0.25;
  if (type === "start_event") return circle(radius - 1.5, 2) + triggerMark(trigger, cx, cy, mark, false);
  if (type === "intermediate_event") return circle(radius - 1, 1.5) + circle(radius - 4, 1.5) + triggerMark(trigger, cx, cy, mark, false);
  if (type === "end_event") return circle(radius - 2.5, 4) + triggerMark(trigger, cx, cy, mark, true);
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

/** @returns The SVG of one element at its size; an event carries the marker of its `trigger`. */
export function shapeSvg(type: DrawnType, width: number, height: number, trigger: EventTrigger = "none"): string {
  const w = Math.max(10, width);
  const h = Math.max(10, height);
  return svgOf(w, h, shapeBody(type, w, h, trigger));
}

/** The corners of the lightning bolt, in units of a tenth of the event's smaller side. */
const BOLT: [number, number][] = [[-0.46, -1.38], [-1.23, 0.31], [-0.31, 0.15], [-0.77, 1.38], [1.08, -0.46], [0.15, -0.31], [0.62, -1.38]];

/** The mark inside an error boundary event's rings. */
function boundaryMark(symbol: BoundarySymbol, cx: number, cy: number, d: number): string {
  if (symbol === "bolt") {
    return `<path d="M${BOLT.map(([x, y]) => `${n(cx + d * x)} ${n(cy + d * y)}`).join("L")}Z" ${stroke(1.2)}/>`;
  }
  if (symbol === "exclamation") {
    return `<path d="M${n(cx)} ${n(cy - d * 1.4)}V${n(cy + d * 0.3)}" ${stroke(2.2)}/><circle cx="${n(cx)}" cy="${n(cy + d * 1.1)}" r="${n(d * 0.4)}" fill="${INK}"/>`;
  }
  const e = d * 1.15;
  return `<path d="M${n(cx - e)} ${n(cy - e)}L${n(cx + e)} ${n(cy + e)}M${n(cx + e)} ${n(cy - e)}L${n(cx - e)} ${n(cy + e)}" ${stroke(2.2)}/>`;
}

/** @returns The SVG of an error boundary event: a filled double circle with the workflow's mark inside. */
export function errorBoundarySvg(width: number, height: number, symbol: BoundarySymbol = "cross"): string {
  const w = Math.max(10, width);
  const h = Math.max(10, height);
  const cx = w / 2;
  const cy = h / 2;
  const radius = Math.min(w, h) / 2;
  const d = Math.min(w, h) * 0.18;
  return svgOf(w, h, (
    `<circle cx="${n(cx)}" cy="${n(cy)}" r="${n(radius - 1)}" fill="#ffffff" stroke="${INK}" stroke-width="1.5"/>`
    + `<circle cx="${n(cx)}" cy="${n(cy)}" r="${n(radius - 4)}" ${stroke(1)}/>${boundaryMark(symbol, cx, cy, d)}`
  ));
}

/** The lines of an element's label, and their block when it is not the element's middle. No name, no lines. */
export function labelPlace(
  type: DrawnType, name: string, width: number, height: number,
): { lines: string[]; block: NonNullable<GraphMarkerText["block"]> | null } {
  if (!name) return { lines: [], block: null };
  const inside = Math.floor((width - 12) / CHAR_WIDTH);
  if (isDrawnActivity(type)) {
    const across = Math.floor((width - 2 * ACTIVITY_TEXT_INSET) / CHAR_WIDTH);
    return { lines: wrapLabel(name, across, Math.max(1, Math.floor((height - 40) / LINE_HEIGHT))), block: null };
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

