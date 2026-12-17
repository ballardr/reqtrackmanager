/**
 * Module: modules/workflow_capture/ChildFlowDiagram
 *
 * A small read-only drawing of the flow of one step's child steps, in the notation of the BPMN view.
 *
 * Responsibilities:
 * - Lay out the children of one parent with `bpmnContent` and `layout` (the layout of the BPMN view and of a drill-in on the
 *   parent), and draw their shapes, labels, connections and error boundary events as one static SVG.
 * - Scale the drawing down to the room it is given, never below `MIN_SCALE`, and scroll inside its own box beyond that; a
 *   drawing that cannot scroll is shrunk further so it is always whole.
 *
 * Design decisions:
 * - A static SVG, not the graph canvas: it holds no tab stop, takes no pointer input and loads no canvas code, so it can sit
 *   in a hover card as well as in a pop-over. It is one image for assistive technology; the child steps are listed as text
 *   beside it by the caller.
 * - Each shape is the BPMN view's own markup (`shapeSvg`) drawn as an `<image>` from a data address, so the markup is never
 *   inserted into the page and a name, which is drawn as SVG text, can never become markup.
 * - The drawing reads the content it is given, so a child step that has not been saved is drawn too.
 *
 * External dependencies: `layoutBpmn`, `bpmnShapes`.
 */
import { useId, useMemo } from "react";

import { errorBoundarySvg, labelPlace, LINE_HEIGHT, shapeSvg } from "./bpmnShapes";
import { bpmnContent, layout } from "./layoutBpmn";
import type { WorkflowContent } from "./types";

/** The smallest scale a drawing is shrunk to; a wider drawing scrolls inside its box, or, where it cannot scroll, is shrunk to `FIT_SCALE`. */
const MIN_SCALE = 0.55;
const FIT_SCALE = 0.3;
/** The ink of the shapes, which the lines match. */
const INK = "#64748b";
/** The dash pattern of a message and of an association line, as in the BPMN view. */
const DASH: Record<string, string> = { message: "6 4", association: "2 3" };
/** The size label text is drawn at. */
const TEXT_SIZE = 10;

const imageOf = (svg: string): string => `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;

/** The point halfway along a line, where its label is written. */
function middleOf(points: readonly [number, number][]): { x: number; y: number } {
  const lengths = points.slice(1).map(([x, y], i) => Math.hypot(x - points[i][0], y - points[i][1]));
  let half = lengths.reduce((a, b) => a + b, 0) / 2;
  for (let i = 0; i < lengths.length; i += 1) {
    if (half <= lengths[i] || i === lengths.length - 1) {
      const t = lengths[i] === 0 ? 0 : Math.min(1, half / lengths[i]);
      return { x: points[i][0] + (points[i + 1][0] - points[i][0]) * t, y: points[i][1] + (points[i + 1][1] - points[i][1]) * t };
    }
    half -= lengths[i];
  }
  return { x: points[0][0], y: points[0][1] };
}

/**
 * @param content The content whose steps are drawn.
 * @param parentId The step whose children are drawn.
 * @param room The width, in pixels, the drawing may take before it scrolls.
 * @param label The accessible name of the drawing.
 * @param scrollable Whether the box scrolls (a tab stop); false in a hover card, which holds none.
 * @returns The drawing, or nothing when the parent has no children.
 */
export function ChildFlowDiagram({
  content, parentId, room, label, scrollable = true,
}: {
  content: WorkflowContent; parentId: string; room: number; label: string; scrollable?: boolean;
}) {
  const markerId = `child-flow-arrow-${useId().replace(/[^a-zA-Z0-9_-]/g, "")}`;
  const laid = useMemo(() => {
    const input = bpmnContent(content, undefined, parentId);
    return input.steps.length === 0 ? null : layout(input);
  }, [content, parentId]);
  if (!laid) return null;
  const size = { width: Math.ceil(laid.width), height: Math.ceil(laid.height) };
  const scale = Math.min(1, Math.max(scrollable ? MIN_SCALE : FIT_SCALE, room / size.width));

  return (
    <div
      className={scrollable ? "child-flow" : "child-flow child-flow--static"}
      {...(scrollable ? { tabIndex: 0, role: "group", "aria-label": `${label}, scrollable`, "data-skip-initial-focus": "" } : {})}
    >
      <svg
        role="img" aria-label={label} viewBox={`0 0 ${size.width} ${size.height}`}
        width={Math.ceil(size.width * scale)} height={Math.ceil(size.height * scale)}
      >
        <defs>
          <marker id={markerId} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0 0L10 5L0 10z" fill={INK} />
          </marker>
        </defs>
        {laid.flows.map((flow) => (
          <g key={flow.id}>
            <polyline
              points={flow.points.map(([x, y]) => `${x},${y}`).join(" ")} fill="none" stroke={INK} strokeWidth={1.5}
              strokeDasharray={DASH[flow.kind]} markerEnd={flow.kind === "association" ? undefined : `url(#${markerId})`}
            />
            {flow.label && (() => {
              const at = middleOf(flow.points);
              return <text x={at.x} y={at.y - 3} textAnchor="middle" fontSize={TEXT_SIZE} className="child-flow__text">{flow.label}</text>;
            })()}
          </g>
        ))}
        {laid.steps.map((step) => {
          const { lines, block } = labelPlace(step.type, step.name, step.width, step.height);
          const centre = step.y + step.height / 2 - (lines.length * LINE_HEIGHT) / 2;
          return (
            <g key={step.id}>
              <image href={imageOf(shapeSvg(step.type, step.width, step.height))} x={step.x} y={step.y} width={step.width} height={step.height} />
              {lines.map((line, number) => (
                <text
                  key={number} className="child-flow__text" fontSize={TEXT_SIZE}
                  textAnchor={block ? (block.align === "left" ? "start" : block.align === "right" ? "end" : "middle") : "middle"}
                  x={block ? step.x + block.x + (block.align === "left" ? 0 : block.align === "right" ? block.width : block.width / 2) : step.x + step.width / 2}
                  y={(block ? step.y + block.y : centre) + LINE_HEIGHT * (number + 0.8)}
                >
                  {line}
                </text>
              ))}
            </g>
          );
        })}
        {laid.boundaries.map((boundary) => (
          <image
            key={boundary.flow_id} href={imageOf(errorBoundarySvg(boundary.width, boundary.height, boundary.symbol))}
            x={boundary.x} y={boundary.y} width={boundary.width} height={boundary.height}
          />
        ))}
      </svg>
    </div>
  );
}
