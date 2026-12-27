/**
 * Module: components/GraphCanvasView
 *
 * The drawing half of the shared graph canvas: React Flow (`@xyflow/react`, MIT) behind the plain props of
 * `GraphCanvas`, loaded lazily by it. Nothing else may import `@xyflow/react` (`scripts/check_graph_canvas_imports.py`).
 *
 * - Turns `GraphCanvasNode`/`GraphCanvasEdge` into React Flow nodes and edges and reports selection, moves and new
 *   connections through callbacks. Eight attach handles per box, shown only near the pointer, on the selected box
 *   and on a focused box (`attachPointVisibility`, set as an element attribute, never React state); lines route
 *   between the points `graphAttachPoints` chooses and follow a box while dragged or resized.
 * - Leaders, loops (`graphSelfLoop`), line hops (`graphLineHops`), multi-line labels, marker nodes and containers
 *   (React Flow places a child relative to its parent, so this file converts to and from absolute coordinates).
 *   In comment mode a click is reported instead of selecting; pins draw in a layer above the canvas (`renderPin`);
 *   pins that opt in and would overlap at the current zoom draw as one marker (`renderCluster`, `graphPinCluster`).
 * - Keyboard: nodes and connections take focus, Enter/Space selects, arrows move, Alt+arrow resizes, Delete or
 *   Backspace asks the consumer to delete (`deleteKeyScope="page"`: anywhere), each with a spoken name.
 *
 * - Gestures: a trackpad pinch zooms (the Control-wheel event browsers send) and a mostly sideways two-finger swipe
 *   pans (`graphWheel`); a vertical wheel keeps zooming.
 *
 * Design: labels are text, never markup; a symbol is an `<img>` of a sanitised data URI (`utils/safeSvgImage`).
 * Lines are straight between attach points, so the canvas and the server's drawing agree. Selection is single and
 * may be controlled (`selected`). A dragged position is kept locally until the consumer's props change.
 * Dependencies: `@xyflow/react`, `utils/safeSvgImage`.
 */
import {
  Background,
  BaseEdge,
  ConnectionMode,
  Controls,
  EdgeLabelRenderer,
  getStraightPath,
  Handle,
  NodeResizer,
  Position,
  ReactFlow,
  useReactFlow,
  useViewport,
  type Connection,
  type Edge,
  type EdgeChange,
  type EdgeProps,
  type Node,
  type NodeChange,
  type NodeProps,
  type FinalConnectionState,
  getViewportForBounds,
  type ReactFlowInstance,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import {
  useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type DragEvent, type KeyboardEvent, type PointerEvent as ReactPointerEvent, type ReactNode,
} from "react";

import { useStrings } from "../context/TerminologyContext";
import { useLatest } from "../hooks/useLatest";
import { isTextEntryTarget, overlayIsOpen } from "../utils/keyboardTargets";
import { safeSvgImage } from "../utils/safeSvgImage";
import "./GraphCanvasView.css";
import {
  GRAPH_DROP_MIME, type GraphCanvasEdge, type GraphCanvasNode, type GraphCanvasPin, type GraphCanvasProps, type GraphCanvasSelection, type GraphLeaderTarget, type GraphLineEnd, type GraphMarkerText, type GraphNodeBadge,
  type GraphNodeOutline, type GraphNodeTone, type GraphPinContext, type GraphPointAnchor, type GraphTextAlign,
} from "./GraphCanvas";
import {
  ATTACH_POINTS, SIDE_POINTS, lineDirections, nearestPoint, outwardDirection, pointXY, routeAttachPoints, type AttachPoint, type BoxGeometry,
} from "./graphAttachPoints";
import { nearBoxIds } from "./graphAttachProximity";
import { lineHops, type HopLine } from "./graphLineHops";
import { insertWaypoint, lineMiddle, linePath, moveWaypoint, removeWaypoint, segmentMiddles, type LineDirections, type LinePoint, type LineShape } from "./graphLinePath";
import { GraphNodeBadges } from "./GraphNodeBadges";
import { DEFAULT_BOX_HEIGHT, DEFAULT_BOX_WIDTH, assignLineAnchors, canvasLines, type LineAnchor } from "./graphLineAnchors";
import { clusterPins } from "./graphPinCluster";
import { pinScale } from "./graphPinScale";
import { selfLoop, selfLoopPath, type LoopPoint } from "./graphSelfLoop";
import { invertKeyHeld, snapApplies, snapCoordinate, snapResize } from "./graphSnap";
import { sidewaysPan } from "./graphWheel";
import { useMeasuredSizes } from "./useMeasuredSizes";

/** A node with no badges (one shared array, so an unchanged node keeps its data identity). */
const NO_BADGES: readonly GraphNodeBadge[] = [];

const DEFAULT_WIDTH = DEFAULT_BOX_WIDTH;
const DEFAULT_HEIGHT = DEFAULT_BOX_HEIGHT;
/** The share of the view left empty around the drawing when it is fitted (React Flow's own default). */
const FIT_PADDING = 0.1;
/** The smallest size a node can be resized to, by pointer or key, and the step of a key resize. */
const MIN_WIDTH = 80;
/** How many levels of container have their own layer below the lines (deeper ones share the top one). */
const CONTAINER_DEPTH_CAP = 7;
const MIN_HEIGHT = 40;
const KEY_RESIZE_STEP = 10;
const RESIZE_KEYS: Record<string, { width: number; height: number }> = {
  ArrowRight: { width: KEY_RESIZE_STEP, height: 0 },
  ArrowLeft: { width: -KEY_RESIZE_STEP, height: 0 },
  ArrowDown: { width: 0, height: KEY_RESIZE_STEP },
  ArrowUp: { width: 0, height: -KEY_RESIZE_STEP },
};

/** The id prefix of the small node that ends a leader at a line's middle or a free position, and of a leader's own line. */
const LEADER_END_PREFIX = "leader-end:";
const LEADER_EDGE_PREFIX = "leader:";
/** The side of a leader's end node, and the end handle's id. */
const LEADER_END_SIZE = 14;
const LEADER_END_HANDLE = "end";

type NodeData = {
  label: string;
  title?: string;
  textAlign?: GraphTextAlign;
  caption?: string;
  badges: readonly GraphNodeBadge[];
  body?: string;
  symbol: string | null;
  symbolHeight?: number;
  minWidth: number;
  minHeight: number;
  fitted: boolean;
  accent?: string;
  dashed?: boolean;
  inset?: number;
  outline: GraphNodeOutline;
  tone?: GraphNodeTone;
  placeholder?: boolean;
  resizable: boolean;
  connectable?: boolean;
  marker: boolean;
  flag?: string;
  markerText?: GraphMarkerText;
  container: boolean;
  titleSide?: "top" | "left";
  titleRule?: boolean;
};
type FlowNode = Node<NodeData, "graph"> | Node<{ free: boolean }, "leaderEnd">;
type GraphFlowNode = Node<NodeData, "graph">;

/**
 * Where each attach point's handle sits. A handle is centred on its point; the position tells React Flow which part
 * of the handle's box a line ends on, so a corner handle uses the side facing outward vertically.
 */
const HANDLE_POSITION: Record<AttachPoint, Position> = {
  top: Position.Top, right: Position.Right, bottom: Position.Bottom, left: Position.Left,
  top_right: Position.Top, bottom_right: Position.Bottom, bottom_left: Position.Bottom, top_left: Position.Top,
};
const HANDLE_STYLE: Partial<Record<AttachPoint, CSSProperties>> = {
  top_right: { top: 0, left: "100%", transform: "translate(-50%, -50%)" },
  bottom_right: { top: "100%", left: "100%", transform: "translate(-50%, -50%)" },
  bottom_left: { top: "100%", left: 0, transform: "translate(-50%, -50%)" },
  top_left: { top: 0, left: 0, transform: "translate(-50%, -50%)" },
};

/**
 * The points of a shaped node's outline in a 0-100 square stretched over the box (the stroke does not stretch), or
 * null for an ellipse and a rectangle (the box's own border).
 */
const OUTLINE_POINTS: Partial<Record<GraphNodeOutline, string>> = {
  "pointed-right": "0,0 88,0 100,50 88,100 0,100",
  "pointed-left": "12,0 100,0 100,100 12,100 0,50",
  "pointed-both": "12,0 88,0 100,50 88,100 12,100 0,50",
};

/** The drawn outline of a shaped node: a filled, stroked polygon or ellipse behind the label. */
function NodeOutline({ outline }: { outline: GraphNodeOutline }) {
  const points = OUTLINE_POINTS[outline];
  return (
    <svg className="graph-node-outline" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true" focusable="false">
      {points ? <polygon points={points} /> : <ellipse cx="50" cy="50" rx="49" ry="49" />}
    </svg>
  );
}

/**
 * The body text of a node, clipped with an ellipsis to the whole lines its space allows (re-measured on resize).
 * Nothing is shown when not even one line fits.
 */
function NodeBody({ text }: { text: string }) {
  const frame = useRef<HTMLSpanElement>(null);
  const [lines, setLines] = useState(0);
  useLayoutEffect(() => {
    const el = frame.current;
    if (!el) return undefined;
    const measure = () => {
      const lineHeight = parseFloat(getComputedStyle(el).lineHeight);
      setLines(lineHeight > 0 ? Math.floor(el.clientHeight / lineHeight) : 0);
    };
    measure();
    if (typeof ResizeObserver === "undefined") return undefined;
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  return (
    <span className="graph-node-body" ref={frame}>
      {lines > 0 && <span style={{ WebkitLineClamp: lines }}>{text}</span>}
    </span>
  );
}

/** @param node A node. @returns Its spoken name: the title and the label, or whichever it has. */
function nodeName(node: Pick<GraphCanvasNode, "title" | "label">): string {
  return node.title && node.label ? `${node.title}: ${node.label}` : node.title || node.label;
}

/** The place and alignment of a marker's text block outside the marker (see `GraphMarkerText.block`). */
function markerBlockStyle(block: NonNullable<GraphMarkerText["block"]>): CSSProperties {
  return { left: block.x, top: block.y, width: block.width, height: block.height, textAlign: block.align };
}

/** One box on the canvas: accent edge, optional symbol and the text label; the eight handles are for drawing lines. */
function GraphNodeBox({ data, selected }: NodeProps<GraphFlowNode>) {
  if (data.marker) {
    return (
      <div className={data.symbol ? "graph-node-marker" : "graph-node-marker graph-node-marker-empty"}>
        {data.symbol && <img className="graph-node-marker-image" src={data.symbol} alt="" />}
        {data.markerText && data.markerText.lines.length > 0 && (
          <span
            className={[
              "graph-node-marker-text", data.markerText.onFill ? "graph-node-marker-text-on-fill" : "",
              data.markerText.block ? "graph-node-marker-text-block" : "",
            ].filter(Boolean).join(" ")}
            style={data.markerText.block ? markerBlockStyle(data.markerText.block) : undefined}
          >
            {data.markerText.lines.join("\n")}
          </span>
        )}
        {data.flag && <span className="graph-node-flag">{data.flag}</span>}
        {SIDE_POINTS.map((point) => (
          <Handle key={point} id={point} type="source" position={HANDLE_POSITION[point]} />
        ))}
      </div>
    );
  }
  const shaped = data.outline !== "rectangle";
  const classes = [
    "graph-node", data.dashed ? "graph-node-dashed" : "", shaped ? "graph-node-shaped" : "",
    data.container ? "graph-node-container" : "",
    data.container && data.titleSide === "left" ? "graph-node-title-left" : "",
    data.container && data.titleRule ? "graph-node-title-rule" : "",
    data.textAlign ? `graph-node-align-${data.textAlign}` : "",
    data.tone ? `graph-node-tone graph-node-tone-${data.tone}` : "",
    data.placeholder ? "graph-node-placeholder" : "",
    data.inset !== undefined ? "graph-node-inset" : "",
    data.fitted ? "graph-node-fitted" : "",
  ].filter(Boolean).join(" ");
  const style: Record<string, string | number> = {};
  if (data.accent) style["--graph-node-accent"] = data.accent;
  if (data.inset !== undefined) style["--graph-node-inset"] = `${data.inset}px`;
  return (
    <>
    <div className={classes} style={Object.keys(style).length > 0 ? (style as CSSProperties) : undefined}>
      {shaped && <NodeOutline outline={data.outline} />}
      {data.resizable && <NodeResizer isVisible={selected} minWidth={data.minWidth} minHeight={data.minHeight} />}
      {data.symbol && (
        <img
          className={data.symbolHeight !== undefined ? "graph-node-symbol graph-node-symbol-fixed" : "graph-node-symbol"} src={data.symbol} alt=""
          style={data.symbolHeight !== undefined ? { height: data.symbolHeight, width: data.symbolHeight } : undefined}
        />
      )}
      <span className={data.body ? "graph-node-text graph-node-text-body" : "graph-node-text"}>
        {data.title && <span className="graph-node-title">{data.title}</span>}
        {data.label && <span className="graph-node-label">{data.label}</span>}
        {data.caption && <span className="graph-node-caption">{data.caption}</span>}
        {data.body && <NodeBody text={data.body} />}
      </span>
      {data.connectable !== false && ATTACH_POINTS.map((point) => (
        <Handle key={point} id={point} type="source" position={HANDLE_POSITION[point]} style={HANDLE_STYLE[point]} />
      ))}
    </div>
    <GraphNodeBadges badges={data.badges} />
    </>
  );
}

/** The end of a leader at a line's middle or a free position: a small dot, visible and draggable only for a free end. */
function LeaderEndNode({ data }: NodeProps<Node<{ free: boolean }, "leaderEnd">>) {
  return (
    <div className={data.free ? "graph-leader-end graph-leader-end-free" : "graph-leader-end"}>
      <Handle id={LEADER_END_HANDLE} type="source" position={Position.Top} isConnectable={false} />
    </div>
  );
}

const NODE_TYPES = { graph: GraphNodeBox, leaderEnd: LeaderEndNode };

/** The text of a line, one block per line break, drawn by HTML over the canvas (anchored by its middle, or by its bottom left corner). */
function EdgeLabel({ text, at, corner, align = "start" }: { text: string; at: LoopPoint; corner?: boolean; align?: "start" | "end" }) {
  const place = corner ? (align === "end" ? "translate(-100%, -100%)" : "translate(0, -100%)") : "translate(-50%, -50%)";
  return (
    <EdgeLabelRenderer>
      <div className={corner ? "graph-edge-label graph-edge-label-corner nodrag nopan" : "graph-edge-label nodrag nopan"} style={{ transform: `${place} translate(${at.x}px, ${at.y}px)` }}>
        {text}
      </div>
    </EdgeLabelRenderer>
  );
}

/** A straight line whose label has line breaks (the built-in line draws one line of text only). */
function GraphLineEdge({ id, sourceX, sourceY, targetX, targetY, markerStart, markerEnd, style, data }: EdgeProps<Edge<{ label?: string }, "multiline">>) {
  const [path, x, y] = getStraightPath({ sourceX, sourceY, targetX, targetY });
  return (
    <>
      <BaseEdge id={id} path={path} markerStart={markerStart} markerEnd={markerEnd} style={style} />
      {data?.label && <EdgeLabel text={data.label} at={{ x, y }} />}
    </>
  );
}

/** What a routed line is given besides React Flow's own props. */
interface RoutedEdgeData extends Record<string, unknown> {
  label?: string;
  /** Where the consumer puts the label, in place of the middle of the line. */
  labelAt?: LinePoint;
  points: LinePoint[];
  shape: LineShape;
  /** True when a selected line shows handles and the vertices can be changed. */
  editable: boolean;
  /** Called once with the whole new list of vertices when a gesture ends. */
  onChange: (points: LinePoint[]) => void;
  /** The grid step to put a dragged vertex on right now, or 0 for none (read when the pointer moves, so a held key counts). */
  grid: () => number;
  /** Opens the line (a double-click on a segment's handle, which sits over the middle of the line, is a double-click on the line). */
  open: () => void;
  /** The path of a line that hops over another (`graphLineHops`); drawn instead of the line's own path except while a vertex is dragged. */
  hopPath?: string;
  /** The sideways shift of the line's lane (`graphLineAnchors`), applied to both ends; none for a line with vertices. */
  shift?: LinePoint;
  /** The directions a Curved line leaves its boxes in (`graphAttachPoints`' `outwardDirection`); none for a free end. */
  directions?: LineDirections;
  /** Exact ends the consumer gave, used in place of the attach points. */
  from?: LinePoint;
  to?: LinePoint;
}

/** How far the pointer must travel, in screen pixels, before a press on a segment's middle adds a vertex. */
const VERTEX_DRAG_THRESHOLD = 4;

/**
 * A line with vertices: the path through them (`graphLinePath`), its label at the middle and, on a selected editable
 * line, a handle on each vertex (drag to move, double-click or Delete to remove) and on each segment's middle (drag
 * to add a vertex).
 */
function GraphRoutedEdge({ sourceX, sourceY, targetX, targetY, markerStart, markerEnd, style, selected, id, data }: EdgeProps<Edge<RoutedEdgeData, "routed">>) {
  const text = useStrings().graphCanvas;
  const { screenToFlowPosition } = useReactFlow();
  const [drag, setDrag] = useState<LinePoint[] | null>(null);
  const gesture = useRef<{ index: number | null; insertAt: number | null; startX: number; startY: number; points: LinePoint[]; changed: boolean } | null>(null);
  const latest = useLatest(data);
  const stored = data?.points ?? [];
  const points = drag ?? stored;
  const shift = data?.shift ?? NO_SHIFT;
  const start = data?.from ?? { x: sourceX + shift.x, y: sourceY + shift.y };
  const end = data?.to ?? { x: targetX + shift.x, y: targetY + shift.y };
  const shape = data?.shape ?? "straight";
  const directions = data?.directions;
  const middle = data?.labelAt ?? lineMiddle(start, points, end, shape, directions);
  const handles = Boolean(selected && data?.editable);

  /** Starts moving vertex `index`, or (`insertAt`) adding one at the segment's middle once the pointer has travelled. */
  const begin = (event: ReactPointerEvent<HTMLElement>, index: number | null, insertAt: number | null) => {
    if (event.button !== 0 || !latest.current?.editable) return;
    event.stopPropagation();
    gesture.current = { index, insertAt, startX: event.clientX, startY: event.clientY, points: stored, changed: false };
  };

  useEffect(() => {
    const move = (event: PointerEvent) => {
      const g = gesture.current;
      if (!g) return;
      if (g.insertAt !== null && Math.hypot(event.clientX - g.startX, event.clientY - g.startY) < VERTEX_DRAG_THRESHOLD) return;
      if (g.insertAt === null && g.index === null) return;
      const at = screenToFlowPosition({ x: event.clientX, y: event.clientY });
      const grid = latest.current?.grid() ?? 0;
      const place = grid > 0 ? { x: snapCoordinate(at.x, grid), y: snapCoordinate(at.y, grid) } : { x: Math.round(at.x), y: Math.round(at.y) };
      if (g.insertAt !== null) {
        const grown = insertWaypoint(g.points, g.insertAt, place);
        if (grown.length === g.points.length) { gesture.current = null; return; }
        g.points = grown;
        g.index = g.insertAt;
        g.insertAt = null;
      } else {
        g.points = moveWaypoint(g.points, g.index as number, place);
      }
      g.changed = true;
      setDrag(g.points);
    };
    const finish = () => {
      const g = gesture.current;
      gesture.current = null;
      if (!g) return;
      setDrag(null);
      if (g.changed) latest.current?.onChange(g.points);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", finish);
    window.addEventListener("pointercancel", finish);
    return () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", finish);
      window.removeEventListener("pointercancel", finish);
    };
  }, [screenToFlowPosition, latest]);

  const remove = (index: number) => latest.current?.onChange(removeWaypoint(stored, index));
  const path = data?.hopPath && !drag ? data.hopPath : linePath(start, points, end, shape, directions);
  return (
    <>
      <BaseEdge id={id} path={path} markerStart={markerStart} markerEnd={markerEnd} style={style} />
      {data?.label && <EdgeLabel text={data.label} at={middle} />}
      {handles && (
        // The handles sit in the label layer, above the line's own end grips (React Flow draws those inside the line, so on a short line
        // they would cover the middle of the segment) and above the boxes.
        <EdgeLabelRenderer>
          {segmentMiddles(start, points, end, shape, directions).map((at, i) => (
            <div
              key={`segment-${i}`} className="graph-segment-handle nopan nodrag" aria-hidden="true"
              style={{ transform: `translate(-50%, -50%) translate(${at.x}px, ${at.y}px)` }}
              onPointerDown={(event) => begin(event, null, i)}
              onDoubleClick={(event) => { event.stopPropagation(); latest.current?.open(); }}
            />
          ))}
          {points.map((at, i) => (
            <div
              key={`vertex-${i}`} className="graph-waypoint nopan nodrag" tabIndex={0} role="button" aria-label={text.waypointAria(i + 1)}
              style={{ transform: `translate(-50%, -50%) translate(${at.x}px, ${at.y}px)` }}
              onPointerDown={(event) => begin(event, i, null)}
              onDoubleClick={(event) => { event.stopPropagation(); remove(i); }}
              onKeyDown={(event) => {
                if (event.key !== "Delete" && event.key !== "Backspace") return;
                event.preventDefault();
                event.stopPropagation();
                remove(i);
              }}
            />
          ))}
        </EdgeLabelRenderer>
      )}
    </>
  );
}

/** A loop on one box: the path and label anchor come from `graphSelfLoop`, passed in `data`. */
function GraphLoopEdge({ id, markerStart, markerEnd, style, data }: EdgeProps<Edge<{ path: string; label?: string; at: LoopPoint; align: "start" | "end" }, "loop">>) {
  if (!data) return null;
  return (
    <>
      <BaseEdge id={id} path={data.path} markerStart={markerStart} markerEnd={markerEnd} style={style} />
      {data.label && <EdgeLabel text={data.label} at={data.at} corner align={data.align} />}
    </>
  );
}

const NO_SHIFT: LinePoint = { x: 0, y: 0 };

const EDGE_TYPES = { multiline: GraphLineEdge, loop: GraphLoopEdge, routed: GraphRoutedEdge };

type Box = BoxGeometry & { marker?: boolean; /** How far a drag or resize in progress has moved the box. */ offset?: LinePoint };

/** The sides a loop on this box may use: a marker's offered points (its drawing is only there), none for a box. */
const loopSides = (box: Box) => (box.marker ? box.points ?? SIDE_POINTS : undefined);

/** A consumer's exact line end, carried along with its box while that is dragged. */
const endAt = (at: LinePoint | undefined, box: Box): LinePoint | undefined =>
  at && { x: at.x + (box.offset?.x ?? 0), y: at.y + (box.offset?.y ?? 0) };

/**
 * Where a line's two ends are: the consumer's exact ends where given, else its attach points joined (`graphLineAnchors`),
 * moved sideways by its lane.
 */
function lineRun(from: Box, to: Box, anchor: LineAnchor, edge?: GraphCanvasEdge): { start: LoopPoint; end: LoopPoint } {
  const a = pointXY(from, anchor.source);
  const b = pointXY(to, anchor.target);
  return {
    start: endAt(edge?.sourceAt, from) ?? { x: a.x + anchor.shift.x, y: a.y + anchor.shift.y },
    end: endAt(edge?.targetAt, to) ?? { x: b.x + anchor.shift.x, y: b.y + anchor.shift.y },
  };
}

/** The directions a Curved line leaves the boxes of `from` and `to` in, or none for another shape (they only shape a Curved line). */
function edgeDirections(from: Box, to: Box, anchor: LineAnchor, via: readonly LinePoint[], shape: LineShape): LineDirections | undefined {
  if (shape !== "curved") return undefined;
  const [start, end] = lineDirections(from, to, anchor.source, anchor.target, via);
  return { start, end };
}

/** The middle of each drawn line, by edge id, from the attach points the line joins. */
function edgeMiddles(boxes: Map<string, Box>, edges: GraphCanvasProps["edges"], anchors: ReadonlyMap<string, LineAnchor>): Map<string, { x: number; y: number }> {
  const middles = new Map<string, { x: number; y: number }>();
  for (const e of edges) {
    const from = boxes.get(e.source);
    const to = boxes.get(e.target);
    const anchor = anchors.get(e.id);
    if (!from || !to || !anchor) continue;
    if (anchor.loopSlot !== undefined) {
      middles.set(e.id, selfLoop(from, anchor.loopSlot, loopSides(from)).label);
      continue;
    }
    const run = lineRun(from, to, anchor, e);
    const shape = e.lineShape ?? "straight";
    middles.set(e.id, lineMiddle(run.start, e.points ?? [], run.end, shape, edgeDirections(from, to, anchor, e.points ?? [], shape)));
  }
  return middles;
}

/** How far a pointer must travel before a press on a pin is a drag and not a click. */
const PIN_DRAG_THRESHOLD = 4;

type PinPlace = { pin: GraphCanvasPin; x: number; y: number; detached: boolean };

/** One pin at its screen position (the canvas position scaled by the zoom, so the marker keeps its size); draggable if movable. */
function PinItem({
  place, renderPin, onMove,
}: {
  place: PinPlace;
  renderPin: (pin: GraphCanvasPin, context: GraphPinContext) => ReactNode;
  onMove?: (pinId: string, at: { x: number; y: number }) => void;
}) {
  const { x: vx, y: vy, zoom } = useViewport();
  const { screenToFlowPosition } = useReactFlow();
  const [drag, setDrag] = useState<{ x: number; y: number } | null>(null);
  const press = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  const justDragged = useRef(false);
  const draggable = place.pin.movable === true && onMove !== undefined;
  const at = drag ?? place;
  const scale = pinScale(zoom, place.pin.scaling);
  const down = (event: ReactPointerEvent<HTMLDivElement>) => {
    // A portalled pop-over's events bubble through React to here; only a press on the marker itself starts a drag.
    if (!draggable || event.button !== 0 || !event.currentTarget.contains(event.target as globalThis.Node)) return;
    press.current = { x: event.clientX, y: event.clientY, moved: false };
  };
  const move = (event: ReactPointerEvent<HTMLDivElement>) => {
    const start = press.current;
    if (!start) return;
    if (!start.moved) {
      if (Math.hypot(event.clientX - start.x, event.clientY - start.y) < PIN_DRAG_THRESHOLD) return;
      start.moved = true;
      event.currentTarget.setPointerCapture(event.pointerId);
    }
    setDrag(screenToFlowPosition({ x: event.clientX, y: event.clientY }));
  };
  const up = (event: ReactPointerEvent<HTMLDivElement>) => {
    const start = press.current;
    press.current = null;
    if (!start?.moved) return;
    justDragged.current = true;
    setDrag(null);
    onMove?.(place.pin.id, screenToFlowPosition({ x: event.clientX, y: event.clientY }));
  };
  // Below the pin's hiding zoom nothing is drawn, so no marker covers a step it is too large for.
  if (scale === null) return null;
  return (
    <div
      className={draggable ? "graph-pin graph-pin-movable" : "graph-pin"}
      style={{ left: at.x * zoom + vx, top: at.y * zoom + vy, ...(place.pin.scaling ? { "--graph-pin-scale": scale } as CSSProperties : {}) }}
      onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={() => { press.current = null; setDrag(null); }}
      onClickCapture={(event) => {
        if (!justDragged.current) return;
        justDragged.current = false;
        event.stopPropagation();
        event.preventDefault();
      }}
    >
      {renderPin(place.pin, { detached: place.detached })}
    </div>
  );
}

/** One group of crowded pins as a single marker at their mean place; it is not draggable. */
function ClusterItem({ pins, x, y, renderCluster }: { pins: GraphCanvasPin[]; x: number; y: number; renderCluster: (pins: GraphCanvasPin[]) => ReactNode }) {
  const { x: vx, y: vy, zoom } = useViewport();
  return (
    <div className="graph-pin" style={{ left: x * zoom + vx, top: y * zoom + vy }}>
      {renderCluster(pins)}
    </div>
  );
}

/**
 * The layer of pins above the canvas; it takes no pointer events itself, only its pins do. Pins that opt in and would
 * overlap at the current zoom are drawn as one marker (`renderCluster`), under the pins that stand alone so an open
 * pin is on top.
 */
function PinLayer({
  places, renderPin, renderCluster, onMove,
}: {
  places: PinPlace[];
  renderPin: (pin: GraphCanvasPin, context: GraphPinContext) => ReactNode;
  renderCluster?: (pins: GraphCanvasPin[]) => ReactNode;
  onMove?: (pinId: string, at: { x: number; y: number }) => void;
}) {
  const { zoom } = useViewport();
  const grouped = useMemo(() => (renderCluster ? clusterPins(places, zoom) : { singles: places, clusters: [] }), [places, zoom, renderCluster]);
  return (
    <div className="graph-pin-layer">
      {renderCluster && grouped.clusters.map((c) => <ClusterItem key={`cluster:${c.key}`} pins={c.pins} x={c.x} y={c.y} renderCluster={renderCluster} />)}
      {grouped.singles.map((place) => <PinItem key={place.pin.id} place={place} renderPin={renderPin} onMove={onMove} />)}
    </div>
  );
}

/**
 * The marker for one end of a leader: the closed arrow or dot (defined once in `LeaderMarkerDefs`) or none. Ids are
 * passed as strings, here and for a connection: React Flow's own arrow has its own colour, which would not follow the
 * line's (theme, selection), and is painted `none` for a line without one.
 */
function leaderMarker(end: GraphLineEnd, ids: LeaderMarkerIds): Edge["markerEnd"] {
  if (end === "arrow") return ids.arrow;
  return end === "dot" ? ids.dot : undefined;
}

/** The ids of the markers lines end in: the arrow and dot, and a connection's hollow circle and arrow. */
interface LeaderMarkerIds {
  arrow: string;
  dot: string;
  circle: string;
  open: string;
}

/** The markers lines may end in: a closed arrow and a small filled circle, both in the colour of the line they end. */
function LeaderMarkerDefs({ ids }: { ids: LeaderMarkerIds }) {
  const id = ids.dot;
  return (
    <svg className="graph-marker-defs" width="0" height="0" aria-hidden="true" focusable="false">
      <defs>
        <marker id={ids.arrow} viewBox="-10 -10 20 20" refX="0" refY="0" markerWidth="24" markerHeight="24" markerUnits="userSpaceOnUse" orient="auto-start-reverse">
          <polyline
            points="-5,-4 0,0 -5,4 -5,-4" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1"
            fill="var(--color-text-muted)" stroke="var(--color-text-muted)" style={{ fill: "context-stroke", stroke: "context-stroke" }}
          />
        </marker>
        <marker id={id} viewBox="0 0 10 10" refX="5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <circle cx="5" cy="5" r="4.5" fill="var(--color-text-muted)" style={{ fill: "context-stroke" }} />
        </marker>
        <marker id={ids.circle} viewBox="0 0 10 10" refX="1" refY="5" markerWidth="9" markerHeight="9" markerUnits="userSpaceOnUse" orient="auto">
          <circle cx="5" cy="5" r="4" fill="var(--color-surface)" stroke="var(--color-text-muted)" strokeWidth="1.2" style={{ stroke: "context-stroke" }} />
        </marker>
        <marker id={ids.open} viewBox="-11 -6 12 12" refX="0" refY="0" markerWidth="12" markerHeight="12" markerUnits="userSpaceOnUse" orient="auto">
          <polygon points="-9,-4.5 0,0 -9,4.5" fill="var(--color-surface)" stroke="var(--color-text-muted)" strokeWidth="1.2" style={{ stroke: "context-stroke" }} />
        </marker>
      </defs>
    </svg>
  );
}

type Moved = Record<string, { x: number; y: number; baseX: number; baseY: number }>;
type Sized = Record<string, { width: number; height: number; baseWidth: number; baseHeight: number }>;

/**
 * Draws the canvas.
 *
 * @param props See `GraphCanvasProps`; `initialView`/`showViewToggle` are handled by `GraphCanvas`.
 */
export function GraphCanvasView({
  nodes,
  edges,
  leaders = [],
  ariaLabel,
  readOnly = false,
  selected,
  onSelect,
  onNodesMove,
  onConnect,
  onConnectEmpty,
  onEdgeAnchorChange,
  onEdgePointsChange: onEdgePointsChangeProp,
  resizable = false,
  fitMaxZoom = 2,
  onNodesResize,
  onDelete,
  deleteKeyScope = "canvas",
  onDropItem,
  onNodeOpen,
  onEdgeOpen,
  onLeaderTargetChange,
  onLeaderPointsChange: onLeaderPointsChangeProp,
  onCanvasClick,
  onBackgroundClick,
  mode = "select",
  onCanvasPoint,
  pins = [],
  renderPin,
  renderCluster,
  onPinMove,
  centerOn,
  lineHops: hopsOn = false,
  snapGrid,
  snapOn = false,
  snapInvertKey,
  attachPointVisibility = "near",
  height = 480,
}: GraphCanvasProps) {
  const text = useStrings().graphCanvas;
  const helpId = useId();
  const markerKey = useId().replace(/:/g, "");
  const markerIds = useMemo<LeaderMarkerIds>(() => ({
    arrow: `graph-arrow-${markerKey}`, dot: `graph-dot-${markerKey}`, circle: `graph-circle-${markerKey}`, open: `graph-open-${markerKey}`,
  }), [markerKey]);
  const commenting = mode === "comment" && onCanvasPoint !== undefined;
  const [moved, setMoved] = useState<Moved>({});
  const [sized, setSized] = useState<Sized>({});
  const { record: recordSizes, measuredAt } = useMeasuredSizes();
  /** A free leader end while it is dragged (and until the consumer's leader reaches it), keyed by leader id. */
  const [endMoved, setEndMoved] = useState<Record<string, { x: number; y: number; baseX: number; baseY: number }>>({});
  const flow = useRef<ReactFlowInstance<FlowNode, Edge> | null>(null);
  /** The geometry a resize last reached, read when it ends (state is not yet committed inside that event). */
  const resizing = useRef<Record<string, { x: number; y: number; width: number; height: number }>>({});
  /** Whether snapping applied while each node was resized; the pointer is released (and the invert key may be too) before the end is reported. */
  const resizeSnapped = useRef<Record<string, boolean>>({});
  const [localSelection, setLocalSelection] = useState<GraphCanvasSelection | null>(null);
  const selection = selected !== undefined ? selected : localSelection;
  /**
   * The selection as the latest change left it. Choosing an element makes React Flow report two changes in one event
   * (old selection cleared through the node callback, new one set through the edge callback, or the reverse); both
   * callbacks would otherwise start from the last render's selection, so the later undid the earlier.
   */
  const latestSelection = useRef(selection);
  useLayoutEffect(() => { latestSelection.current = selection; }, [selection]);

  // Snap to grid: the person's setting, inverted while the invert key is held during a pointer drag or resize. The key is
  // tracked on the window (focus may be anywhere) and counts only while a pointer press began on a node or a resize handle.
  const [invertHeld, setInvertHeld] = useState(false);
  const [gesture, setGesture] = useState(false);
  const snapping = snapGrid !== undefined && snapGrid > 0 && snapApplies(snapOn, invertHeld, gesture);
  const snapRef = useLatest({ size: snapGrid ?? 0, on: snapping });
  const onEdgePointsChange = useLatest(onEdgePointsChangeProp);
  const onLeaderPointsChange = useLatest(onLeaderPointsChangeProp);
  const onEdgeOpenRef = useLatest(onEdgeOpen);
  const pointsEditable = onEdgePointsChangeProp !== undefined;
  useEffect(() => {
    if (snapGrid === undefined || snapInvertKey === undefined) return undefined;
    // A modifier is read from the event's own flags, which are right even when an earlier key-up was never received (an
    // operating system screenshot shortcut swallows it); any other key is tracked from its key-down and key-up events.
    const track = (down: boolean) => (event: globalThis.KeyboardEvent | globalThis.MouseEvent) => {
      const held = invertKeyHeld(event, snapInvertKey);
      if (held !== undefined) setInvertHeld(held);
      else if ("key" in event && event.key === snapInvertKey) setInvertHeld(down);
    };
    const press = track(true);
    const release = track(false);
    const sync = track(false);
    const clear = () => { setInvertHeld(false); setGesture(false); };
    const endGesture = () => setGesture(false);
    window.addEventListener("keydown", press);
    window.addEventListener("keyup", release);
    window.addEventListener("blur", clear);
    window.addEventListener("pointerup", endGesture);
    window.addEventListener("pointercancel", endGesture);
    window.addEventListener("mousedown", sync, true);
    window.addEventListener("mousemove", sync, true);
    return () => {
      window.removeEventListener("keydown", press);
      window.removeEventListener("keyup", release);
      window.removeEventListener("blur", clear);
      window.removeEventListener("pointerup", endGesture);
      window.removeEventListener("pointercancel", endGesture);
      window.removeEventListener("mousedown", sync, true);
      window.removeEventListener("mousemove", sync, true);
    };
  }, [snapGrid, snapInvertKey]);

  const labels = useMemo(() => new Map(nodes.map((n) => [n.id, n.label])), [nodes]);

  /** The node each node sits inside: unknown ids, a node's own id and a loop of parents are ignored. */
  const parents = useMemo(() => {
    const ids = new Set(nodes.map((n) => n.id));
    const map = new Map<string, string>();
    for (const n of nodes) if (n.parentId !== undefined && n.parentId !== n.id && ids.has(n.parentId)) map.set(n.id, n.parentId);
    for (const id of [...map.keys()]) {
      const seen = new Set([id]);
      let cur = id;
      while (map.has(cur)) {
        cur = map.get(cur)!;
        if (seen.has(cur)) { map.delete(id); break; }
        seen.add(cur);
      }
    }
    return map;
  }, [nodes]);

  /** Every node's box in absolute canvas units, with a local move or resize applied until the consumer's props catch up. */
  const boxes = useMemo(() => {
    const map = new Map<string, Box>();
    for (const n of nodes) {
      const o = moved[n.id];
      const position = o && o.baseX === n.x && o.baseY === n.y ? { x: o.x, y: o.y } : { x: n.x, y: n.y };
      const baseWidth = n.width ?? DEFAULT_WIDTH;
      const baseHeight = n.height ?? DEFAULT_HEIGHT;
      const z = sized[n.id];
      const keep = z && z.baseWidth === baseWidth && z.baseHeight === baseHeight;
      map.set(n.id, {
        ...position, width: keep ? z.width : baseWidth, height: keep ? z.height : baseHeight,
        points: n.attachPoints ?? (n.marker ? SIDE_POINTS : undefined), marker: n.marker === true,
        offset: { x: position.x - n.x, y: position.y - n.y },
      });
    }
    return map;
  }, [nodes, moved, sized]);

  // The text blocks of markers whose label lies outside the marker, in absolute canvas units. React Flow's own fit measures only the
  // nodes, so the opening view adds these to the bounds it fits (`fitContent`); padding the view instead took the label's whole
  // length from every edge of a small drawing and zoomed it far out.
  const labelRects = useMemo(() => {
    const rects: { x: number; y: number; width: number; height: number }[] = [];
    for (const n of nodes) {
      const block = n.marker ? n.markerText?.block : undefined;
      const box = boxes.get(n.id);
      if (block && box) rects.push({ x: box.x + block.x, y: box.y + block.y, width: block.width, height: block.height });
    }
    return rects;
  }, [nodes, boxes]);
  const labelRectsRef = useLatest(labelRects);
  const wrapperRef = useRef<HTMLDivElement>(null);

  // A two-finger swipe that is mostly sideways pans the canvas. The listener is native and in the capture phase so it runs
  // before React Flow's own wheel handler (which would read the swipe as a zoom) and may cancel the page's scroll.
  useEffect(() => {
    const root = wrapperRef.current;
    if (!root) return undefined;
    const onWheel = (event: WheelEvent) => {
      const distance = sidewaysPan(event);
      const instance = flow.current;
      if (distance === null || !instance) return;
      event.preventDefault();
      event.stopPropagation();
      const view = instance.getViewport();
      void instance.setViewport({ ...view, x: view.x - distance });
    };
    root.addEventListener("wheel", onWheel, { capture: true, passive: false });
    return () => root.removeEventListener("wheel", onWheel, { capture: true });
  }, []);

  /**
   * Fits the view to every node and every label placed outside its marker, with the usual padding and never past
   * `fitMaxZoom`. With no such label the result is React Flow's own fit. It is computed here rather than asked of
   * `instance.fitView`: that promise is never settled when the call arrives while the fit on load is finishing.
   */
  const fitContent = useCallback((instance: ReactFlowInstance<FlowNode, Edge>, duration: number) => {
    const all = instance.getNodes().filter((n) => !n.hidden);
    const bounds = all.length > 0 ? instance.getNodesBounds(all) : null;
    let left = bounds ? bounds.x : Infinity;
    let top = bounds ? bounds.y : Infinity;
    let right = bounds ? bounds.x + bounds.width : -Infinity;
    let bottom = bounds ? bounds.y + bounds.height : -Infinity;
    for (const r of labelRectsRef.current) {
      left = Math.min(left, r.x);
      top = Math.min(top, r.y);
      right = Math.max(right, r.x + r.width);
      bottom = Math.max(bottom, r.y + r.height);
    }
    const size = wrapperRef.current?.getBoundingClientRect();
    if (left === Infinity || !size || size.width === 0 || size.height === 0) return Promise.resolve(false);
    const view = getViewportForBounds({ x: left, y: top, width: right - left, height: bottom - top }, size.width, size.height, 0.1, fitMaxZoom, FIT_PADDING);
    return instance.setViewport(view, { duration });
  }, [fitMaxZoom, labelRectsRef, wrapperRef]);

  // Attach points near the pointer: the boxes the pointer is near carry `data-attach-near` on their element (the stylesheet shows
  // their points). It is set from a pointer move through the DOM, never through state, so a move re-renders nothing; the work
  // is one pass over the boxes per animation frame. Read-only and comment mode draw no points, so they track nothing.
  const nearIds = useRef<Set<string>>(new Set());
  const pointer = useRef<{ x: number; y: number } | null>(null);
  const frame = useRef(0);
  const tracking = attachPointVisibility === "near" && !readOnly && !commenting;
  const containerIds = useMemo(() => new Set(nodes.filter((n) => n.container).map((n) => n.id)), [nodes]);
  const latestBoxes = useLatest(boxes);
  const latestContainers = useLatest(containerIds);
  const markNear = useCallback((ids: Set<string>) => {
    const root = wrapperRef.current;
    if (!root) return;
    const mark = (id: string, near: boolean) => {
      const el = root.querySelector(`.react-flow__node[data-id="${CSS.escape(id)}"]`);
      if (near) el?.setAttribute("data-attach-near", "true");
      else el?.removeAttribute("data-attach-near");
    };
    for (const id of nearIds.current) if (!ids.has(id)) mark(id, false);
    for (const id of ids) if (!nearIds.current.has(id)) mark(id, true);
    nearIds.current = ids;
  }, []);
  const trackPointer = useCallback((event: { clientX: number; clientY: number }) => {
    pointer.current = { x: event.clientX, y: event.clientY };
    if (frame.current !== 0) return;
    frame.current = requestAnimationFrame(() => {
      frame.current = 0;
      const instance = flow.current;
      const screen = pointer.current;
      if (!instance || !screen) return;
      const at = instance.screenToFlowPosition(screen);
      const entries = Array.from(latestBoxes.current, ([id, box]): [string, Box & { container: boolean }] => [id, { ...box, container: latestContainers.current.has(id) }]);
      markNear(nearBoxIds(entries, at, instance.getZoom()));
    });
  }, [latestBoxes, latestContainers, markNear]);
  const clearNear = useCallback(() => {
    pointer.current = null;
    if (frame.current !== 0) { cancelAnimationFrame(frame.current); frame.current = 0; }
    markNear(new Set());
  }, [markNear]);
  useEffect(() => {
    if (!tracking) clearNear();
    return clearNear;
  }, [tracking, clearNear]);

  // A local move, resize or leader end lasts only until the consumer's props catch up. Once the base it was measured from
  // has changed it is spent, and is dropped: kept, it would apply again whenever the consumer's value returned to that base,
  // so an undo of the move would leave the box where it was dragged.
  const spentMoves = Object.keys(moved).filter((id) => {
    const n = nodes.find((candidate) => candidate.id === id);
    return !n || n.x !== moved[id].baseX || n.y !== moved[id].baseY;
  });
  if (spentMoves.length > 0) setMoved((m) => Object.fromEntries(Object.entries(m).filter(([id]) => !spentMoves.includes(id))));
  const spentSizes = Object.keys(sized).filter((id) => {
    const n = nodes.find((candidate) => candidate.id === id);
    return !n || (n.width ?? DEFAULT_WIDTH) !== sized[id].baseWidth || (n.height ?? DEFAULT_HEIGHT) !== sized[id].baseHeight;
  });
  if (spentSizes.length > 0) setSized((m) => Object.fromEntries(Object.entries(m).filter(([id]) => !spentSizes.includes(id))));
  const spentEnds = Object.keys(endMoved).filter((id) => {
    const l = leaders.find((candidate) => candidate.id === id);
    return !l || (l.to.kind === "point" && (l.to.x !== endMoved[id].baseX || l.to.y !== endMoved[id].baseY));
  });
  if (spentEnds.length > 0) setEndMoved((m) => Object.fromEntries(Object.entries(m).filter(([id]) => !spentEnds.includes(id))));

  /** The nodes inside each node, at any depth. */
  const descendantsOf = useCallback(
    (id: string): string[] => {
      const found: string[] = [];
      const queue = [id];
      while (queue.length > 0) {
        const at = queue.pop()!;
        for (const [child, parent] of parents) if (parent === at) { found.push(child); queue.push(child); }
      }
      return found;
    },
    [parents],
  );

  /** How many parents a node has above it; a parent is drawn before (below) its children. */
  const depthOf = useCallback((id: string) => {
    let depth = 0;
    for (let cur = parents.get(id); cur !== undefined; cur = parents.get(cur)) depth += 1;
    return depth;
  }, [parents]);

  const flowNodes = useMemo<GraphFlowNode[]>(() => {
    const ordered = parents.size > 0 ? [...nodes].sort((a, b) => depthOf(a.id) - depthOf(b.id)) : nodes;
    return ordered.map((n) => {
      const box = boxes.get(n.id)!;
      const parent = parents.get(n.id);
      const parentBox = parent !== undefined ? boxes.get(parent) : undefined;
      return {
        id: n.id,
        type: "graph",
        // React Flow positions a child relative to its parent; the consumer's coordinates stay absolute.
        position: parentBox ? { x: box.x - parentBox.x, y: box.y - parentBox.y } : { x: box.x, y: box.y },
        ...(parentBox ? { parentId: parent, ...(n.movable === false || n.leavesParent === true ? {} : { extent: "parent" as const }) } : {}),
        // A shape that cannot be dragged is still a shape: a press on it never pans the canvas (a container, a large background, still does).
        ...(n.movable === false ? { draggable: false, ...(n.marker === true ? { className: "nopan" } : {}) } : {}),
        // A container's tint is drawn behind the lines and labels inside it (a deeper container above a shallower one), never over them.
        ...(n.container ? { zIndex: Math.min(depthOf(n.id), CONTAINER_DEPTH_CAP) - (CONTAINER_DEPTH_CAP + 1) } : {}),
        width: box.width,
        height: box.height,
        ...measuredAt(n.id, box.width, box.height),
        selected: selection?.kind === "node" && selection.id === n.id,
        ariaLabel: text.nodeAria(nodeName(n)),
        data: {
          label: n.label, title: n.title, textAlign: n.textAlign, caption: n.caption, badges: n.marker ? NO_BADGES : n.badges ?? NO_BADGES, body: n.body, symbol: n.symbolSvg ? safeSvgImage(n.symbolSvg) : null, symbolHeight: n.symbolHeight,
          minWidth: n.minWidth ?? MIN_WIDTH, minHeight: n.minHeight ?? MIN_HEIGHT, fitted: n.minHeight !== undefined,
          accent: n.accent, dashed: n.dashed, inset: n.inset, outline: n.outline ?? "rectangle", tone: n.tone, placeholder: n.placeholder,
          resizable: (n.resizable ?? resizable) && !readOnly && !n.marker, marker: n.marker === true, flag: n.marker ? n.flag : undefined, markerText: n.marker ? n.markerText : undefined, container: n.container === true,
          titleSide: n.titleSide, titleRule: n.titleRule, connectable: n.connectable,
        },
      };
    });
  }, [nodes, boxes, parents, depthOf, selection, text, resizable, readOnly, measuredAt]);

  // Where every line meets its boxes, looking at all of them together so none draws over another (`graphLineAnchors`).
  const anchors = useMemo<Map<string, LineAnchor>>(
    () => assignLineAnchors(boxes, canvasLines(edges)),
    [boxes, edges],
  );

  const flowEdges = useMemo<Edge[]>(() => {
    return edges.flatMap<Edge>((e) => {
      const from = boxes.get(e.source);
      const to = boxes.get(e.target);
      const anchor = anchors.get(e.id);
      if (!from || !to || !anchor) return [];
      const direction = e.direction ?? "forward";
      const loop = anchor.loopSlot !== undefined;
      // A loop's shape is fixed; React Flow only needs a handle that exists on the box (every box has "top").
      const via = e.points ?? [];
      const { source: sourceHandle, target: targetHandle } = anchor;
      const laned = anchor.shift.x !== 0 || anchor.shift.y !== 0;
      const multiline = e.label !== undefined && e.label.includes("\n");
      // Every line of an editable canvas is drawn by the routed edge, so its label looks the same selected or not and a drag can add a vertex.
      const editable = !readOnly && !commenting && pointsEditable && e.routable !== false;
      const exact = e.sourceAt !== undefined || e.targetAt !== undefined;
      const routed = !loop && (exact || via.length > 0 || laned || (e.lineShape ?? "straight") !== "straight" || (!readOnly && pointsEditable && e.routable !== false));
      const loopShape = loop ? selfLoop(from, anchor.loopSlot, loopSides(from)) : null;
      const shape = loopShape
        ? { type: "loop", data: { path: selfLoopPath(loopShape), label: e.label, at: loopShape.label, align: loopShape.align } }
        : routed
          ? {
            type: "routed",
            data: {
              label: e.label, labelAt: e.labelAt, points: via, shape: e.lineShape ?? "straight", editable, shift: exact ? NO_SHIFT : anchor.shift,
              from: endAt(e.sourceAt, from), to: endAt(e.targetAt, to),
              directions: edgeDirections(from, to, anchor, via, e.lineShape ?? "straight"),
              onChange: (next: LinePoint[]) => onEdgePointsChange.current?.(e.id, next),
              grid: () => (snapRef.current.on ? snapRef.current.size : 0),
              open: () => onEdgeOpenRef.current?.(e.id),
            } satisfies RoutedEdgeData,
          }
          : multiline ? { type: "multiline", data: { label: e.label } } : { type: "straight", label: e.label };
      return [{
        id: e.id,
        source: e.source,
        target: e.target,
        sourceHandle,
        targetHandle,
        ...shape,
        selected: selection?.kind === "edge" && selection.id === e.id,
        reconnectable: !readOnly && onEdgeAnchorChange !== undefined && !loop,
        ariaLabel: text.edgeAria(labels.get(e.source) ?? e.source, labels.get(e.target) ?? e.target, e.label),
        markerEnd: e.endDecoration === "open-arrow" ? markerIds.open : direction === "none" ? undefined : markerIds.arrow,
        markerStart: e.startDecoration === "circle" ? markerIds.circle : direction === "both" ? markerIds.arrow : undefined,
        style: { stroke: e.color, strokeDasharray: e.dashPattern ?? (e.dashed ? "6 4" : undefined) },
      }];
    });
  }, [edges, boxes, anchors, selection, labels, text, readOnly, commenting, onEdgeAnchorChange, pointsEditable, onEdgePointsChange, onEdgeOpenRef, snapRef, markerIds]);

  /** Tells the consumer a leader's vertices changed, and the grid step a dragged vertex lands on right now (0 for none). */
  const leaderPointsChanged = useCallback((id: string, next: LinePoint[]) => onLeaderPointsChange.current?.(id, next), [onLeaderPointsChange]);
  const gridNow = useCallback(() => (snapRef.current.on ? snapRef.current.size : 0), [snapRef]);

  /** The leaders whose node and target are on the canvas, as React Flow edges plus the small end nodes some of them need. */
  const flowLeaders = useMemo(() => {
    const middles = edgeMiddles(boxes, edges, anchors);
    const built = leaders.flatMap<{ line: Edge; end?: Node<{ free: boolean }, "leaderEnd">; run: HopLine }>((l) => {
      const start = boxes.get(l.from);
      if (!start) return [];
      const via = l.points ?? [];
      const editable = !readOnly && !commenting && onLeaderPointsChangeProp !== undefined;
      const common = {
        id: LEADER_EDGE_PREFIX + l.id, source: l.from, type: "routed",
        className: selection?.kind === "node" && selection.id === l.from ? "graph-leader graph-leader-of-selected" : "graph-leader",
        selected: selection?.kind === "leader" && selection.id === l.id,
        ariaLabel: text.leaderAria(labels.get(l.from) ?? l.from, ""),
        markerStart: leaderMarker(l.startEnd ?? "none", markerIds),
        markerEnd: leaderMarker(l.endEnd ?? "arrow", markerIds),
        reconnectable: !readOnly && onLeaderTargetChange !== undefined ? ("target" as const) : false,
        data: {
          points: via, shape: l.lineShape ?? "straight", editable,
          onChange: (next: LinePoint[]) => leaderPointsChanged(l.id, next),
          grid: gridNow,
          open: () => undefined,
        } satisfies RoutedEdgeData,
      };
      const curved = (l.lineShape ?? "straight") === "curved";
      if (l.to.kind === "node") {
        const target = boxes.get(l.to.id);
        if (!target || l.to.id === l.from) return [];
        const [sourceHandle, targetHandle] = routeAttachPoints(start, target, l.fromPoint, undefined, via);
        let directions: LineDirections | undefined;
        if (curved) {
          const [from, into] = lineDirections(start, target, sourceHandle, targetHandle, via);
          directions = { start: from, end: into };
        }
        const run = { id: l.id, start: pointXY(start, sourceHandle), points: via, end: pointXY(target, targetHandle), shape: l.lineShape ?? "straight", directions };
        return [{ line: { ...common, data: { ...common.data, directions }, target: l.to.id, sourceHandle, targetHandle }, run }];
      }
      let at: { x: number; y: number } | undefined;
      if (l.to.kind === "edge") at = middles.get(l.to.id);
      else {
        const o = endMoved[l.id];
        at = o && o.baseX === l.to.x && o.baseY === l.to.y ? { x: o.x + LEADER_END_SIZE / 2, y: o.y + LEADER_END_SIZE / 2 } : { x: l.to.x, y: l.to.y };
      }
      if (!at) return [];
      const free = l.to.kind === "point";
      const end: Node<{ free: boolean }, "leaderEnd"> = {
        id: LEADER_END_PREFIX + l.id, type: "leaderEnd", position: { x: at.x - LEADER_END_SIZE / 2, y: at.y - LEADER_END_SIZE / 2 },
        width: LEADER_END_SIZE, height: LEADER_END_SIZE, ...measuredAt(LEADER_END_PREFIX + l.id, LEADER_END_SIZE, LEADER_END_SIZE),
        data: { free }, selectable: false, focusable: false, connectable: false,
        draggable: free && !readOnly && onLeaderTargetChange !== undefined,
      };
      const sourceHandle = l.fromPoint ?? nearestPoint(start, via[0] ?? at);
      // The free end (a point, or the middle of a line) arrives along the chord, so only the end at the note has a direction.
      const directions: LineDirections | undefined = curved ? { start: outwardDirection(start, sourceHandle, via[0] ?? at), end: null } : undefined;
      const run = { id: l.id, start: pointXY(start, sourceHandle), points: via, end: at, shape: l.lineShape ?? "straight", directions };
      return [{ end, line: { ...common, data: { ...common.data, directions }, target: LEADER_END_PREFIX + l.id, sourceHandle, targetHandle: LEADER_END_HANDLE }, run }];
    });
    return { ends: built.flatMap((b) => (b.end ? [b.end] : [])), lines: built.map((b) => b.line), runs: built.map((b) => b.run) };
  }, [leaders, boxes, edges, endMoved, selection, readOnly, commenting, labels, text, markerIds, onLeaderTargetChange, onLeaderPointsChangeProp, leaderPointsChanged, gridNow, anchors, measuredAt]);

  /** Where each pin is drawn: on its node's top-right corner or its line's middle, else at its own place. */
  const pinPlaces = useMemo<PinPlace[]>(() => {
    if (pins.length === 0) return [];
    const middles = edgeMiddles(boxes, edges, anchors);
    return pins.map((pin) => {
      const anchor = pin.anchor;
      if (anchor?.kind === "node") {
        const box = boxes.get(anchor.id);
        if (box) return { pin, x: box.x + box.width, y: box.y, detached: false };
      } else if (anchor?.kind === "edge") {
        const middle = middles.get(anchor.id);
        if (middle) return { pin, ...middle, detached: false };
      }
      return { pin, x: pin.x, y: pin.y, detached: anchor !== undefined };
    });
  }, [pins, boxes, edges, anchors]);

  /** The topmost node holding a canvas position (a pin dropped on it is anchored to it), else empty canvas. */
  const anchorAt = useCallback(
    (point: { x: number; y: number }): GraphPointAnchor => {
      for (let i = flowNodes.length - 1; i >= 0; i--) {
        const n = flowNodes[i];
        const box = boxes.get(n.id);
        if (box && point.x >= box.x && point.x <= box.x + box.width && point.y >= box.y && point.y <= box.y + box.height) {
          return { kind: "node", id: n.id };
        }
      }
      return { kind: "none" };
    },
    [flowNodes, boxes],
  );

  const choose = useCallback(
    (next: GraphCanvasSelection | null) => {
      latestSelection.current = next;
      setLocalSelection(next);
      onSelect?.(next);
    },
    [onSelect],
  );

  /** Applies a batch of select changes in order, so "deselect old, select new" ends on the new one. */
  const applySelect = useCallback(
    (kind: "node" | "edge", changes: { type: string; id?: string; selected?: boolean }[]) => {
      let next = latestSelection.current;
      let changed = false;
      for (const c of changes) {
        if (c.type !== "select" || c.id === undefined) continue;
        // A leader is an edge to React Flow; the consumer sees it as its own kind, under its own id.
        const leader = kind === "edge" && c.id.startsWith(LEADER_EDGE_PREFIX);
        const which = leader ? "leader" : kind;
        const id = leader ? c.id.slice(LEADER_EDGE_PREFIX.length) : c.id;
        if (c.selected) {
          next = { kind: which, id };
          changed = true;
        } else if (next?.kind === which && next.id === id) {
          next = null;
          changed = true;
        }
      }
      if (changed) choose(next);
    },
    [choose],
  );

  const onNodesChange = useCallback(
    (allChanges: NodeChange<FlowNode>[]) => {
      recordSizes(allChanges);
      const isLeaderEnd = (c: NodeChange<FlowNode>) => "id" in c && c.id.startsWith(LEADER_END_PREFIX);
      for (const c of allChanges.filter(isLeaderEnd)) {
        if (readOnly || c.type !== "position" || !c.position) continue;
        const leaderId = c.id.slice(LEADER_END_PREFIX.length);
        const leader = leaders.find((l) => l.id === leaderId);
        if (!leader || leader.to.kind !== "point") continue;
        // The end is a small node placed by its top-left corner; the point it stands for is its centre, and that is what snaps.
        const grid = snapRef.current;
        const centreX = grid.on ? snapCoordinate(c.position.x + LEADER_END_SIZE / 2, grid.size) : c.position.x + LEADER_END_SIZE / 2;
        const centreY = grid.on ? snapCoordinate(c.position.y + LEADER_END_SIZE / 2, grid.size) : c.position.y + LEADER_END_SIZE / 2;
        setEndMoved((m) => ({ ...m, [leaderId]: { x: centreX - LEADER_END_SIZE / 2, y: centreY - LEADER_END_SIZE / 2, baseX: leader.to.kind === "point" ? leader.to.x : 0, baseY: leader.to.kind === "point" ? leader.to.y : 0 } }));
        if (c.dragging !== true) {
          onLeaderTargetChange?.(leaderId, { kind: "point", x: Math.round(centreX), y: Math.round(centreY) });
        }
      }
      const changes = allChanges.filter((c) => !isLeaderEnd(c)) as NodeChange<GraphFlowNode>[];
      if (!commenting) applySelect("node", changes);
      const base = new Map(nodes.map((n) => [n.id, n]));
      const resizingIds = new Set<string>();
      for (const c of changes) if (c.type === "dimensions" && c.resizing === true) resizingIds.add(c.id);
      // React Flow reports a child's position relative to its parent; the consumer's coordinates are absolute. A parent is
      // resolved before its children, so a child moved in the same batch (a resize from the top or left edge keeps the
      // children where they were) is placed against its parent's new position.
      const absolute = new Map<string, { x: number; y: number }>();
      const positioned = changes.filter((c): c is NodeChange<GraphFlowNode> & { type: "position"; position: { x: number; y: number } } => c.type === "position" && c.position !== undefined);
      positioned.sort((a, b) => depthOf(a.id) - depthOf(b.id));
      for (const c of positioned) {
        const parent = parents.get(c.id);
        const parentAt = parent !== undefined ? (absolute.get(parent) ?? boxes.get(parent)) : undefined;
        absolute.set(c.id, parentAt ? { x: parentAt.x + c.position.x, y: parentAt.y + c.position.y } : { x: c.position.x, y: c.position.y });
      }
      const finished: { id: string; x: number; y: number }[] = [];
      const resized: { id: string; x: number; y: number; width: number; height: number }[] = [];
      const patch: Moved = {};
      const sizePatch: Sized = {};
      for (const c of changes) {
        if (readOnly) break;
        if (c.type === "add") continue;
        const n = base.get(c.id);
        if (!n) continue;
        if (c.type === "position" && c.position) {
          const at = absolute.get(c.id)!;
          patch[c.id] = { x: at.x, y: at.y, baseX: n.x, baseY: n.y };
          // A resize from the top or left edge moves the node too; that is part of the resize, not a move.
          if (resizingIds.has(c.id)) {
            resizing.current[c.id] = { ...(resizing.current[c.id] ?? { width: n.width ?? DEFAULT_WIDTH, height: n.height ?? DEFAULT_HEIGHT }), x: at.x, y: at.y };
          } else {
            // A child kept in place while its container is resized from the top or left has not moved: nothing to report.
            const keptInPlace = resizingIds.has(parents.get(c.id) ?? "");
            if (c.dragging !== true && !keptInPlace) finished.push({ id: c.id, x: Math.round(at.x), y: Math.round(at.y) });
            // Moving a node moves what is inside it, and the consumer hears about those too.
            const before = boxes.get(c.id);
            for (const inner of before ? descendantsOf(c.id) : []) {
              const box = boxes.get(inner);
              const innerBase = base.get(inner);
              if (!box || !innerBase || absolute.has(inner)) continue;
              const x = box.x + at.x - before!.x;
              const y = box.y + at.y - before!.y;
              patch[inner] = { x, y, baseX: innerBase.x, baseY: innerBase.y };
              if (c.dragging !== true) finished.push({ id: inner, x: Math.round(x), y: Math.round(y) });
            }
          }
        } else if (c.type === "dimensions" && c.dimensions && c.dimensions.width > 0 && c.dimensions.height > 0 && c.resizing === true) {
          // A node measured as empty (its frame was momentarily not laid out) is not a size the person chose.
          const { width, height } = c.dimensions;
          sizePatch[c.id] = { width, height, baseWidth: n.width ?? DEFAULT_WIDTH, baseHeight: n.height ?? DEFAULT_HEIGHT };
          const last = resizing.current[c.id] ?? { x: n.x, y: n.y, width, height };
          resizing.current[c.id] = { ...last, width, height };
          resizeSnapped.current[c.id] = snapRef.current.on;
        } else if (c.type === "dimensions" && c.resizing === false) {
          const last = resizing.current[c.id];
          delete resizing.current[c.id];
          if (last) {
            const reached = {
              x: Math.round(last.x), y: Math.round(last.y),
              width: Math.round(c.dimensions && c.dimensions.width > 0 ? c.dimensions.width : last.width),
              height: Math.round(c.dimensions && c.dimensions.height > 0 ? c.dimensions.height : last.height),
            };
            // The pointer snaps in grid steps from where the resize began; on release the four edges themselves are put on the grid.
            const grid = { size: snapRef.current.size, on: resizeSnapped.current[c.id] ?? snapRef.current.on };
            delete resizeSnapped.current[c.id];
            const before = { x: n.x, y: n.y, width: n.width ?? DEFAULT_WIDTH, height: n.height ?? DEFAULT_HEIGHT };
            const final = grid.on ? snapResize(before, reached, grid.size, n.minWidth ?? MIN_WIDTH, n.minHeight ?? MIN_HEIGHT) : reached;
            if (grid.on) {
              patch[c.id] = { x: final.x, y: final.y, baseX: n.x, baseY: n.y };
              sizePatch[c.id] = { width: final.width, height: final.height, baseWidth: n.width ?? DEFAULT_WIDTH, baseHeight: n.height ?? DEFAULT_HEIGHT };
            }
            resized.push({ id: c.id, ...final });
          }
        }
      }
      if (Object.keys(patch).length > 0) setMoved((m) => ({ ...m, ...patch }));
      if (Object.keys(sizePatch).length > 0) setSized((m) => ({ ...m, ...sizePatch }));
      if (finished.length > 0) onNodesMove?.(finished);
      if (resized.length > 0) onNodesResize?.(resized);
    },
    [applySelect, commenting, nodes, boxes, parents, depthOf, descendantsOf, leaders, readOnly, snapRef, onNodesMove, onNodesResize, onLeaderTargetChange, recordSizes],
  );

  const onEdgesChange = useCallback((changes: EdgeChange[]) => { if (!commenting) applySelect("edge", changes); }, [applySelect, commenting]);

  const handleConnect = useCallback(
    (c: Connection) => {
      if (c.source && c.target) {
        onConnect?.(c.source, c.target, {
          sourcePoint: (c.sourceHandle as AttachPoint | null) ?? undefined,
          targetPoint: (c.targetHandle as AttachPoint | null) ?? undefined,
        });
      }
    },
    [onConnect],
  );

  /**
   * A line drawn from a node and released where no handle took it: on a line, a node's body or empty canvas. The
   * consumer is told what it landed on (a leader's end, for an annotation); a connection from a box ignores it.
   */
  const handleConnectEnd = useCallback(
    (event: MouseEvent | TouchEvent, state: FinalConnectionState) => {
      if (state.isValid || !flow.current || !onConnectEmpty || !state.fromNode || !state.fromHandle) return;
      const via = { sourcePoint: (state.fromHandle.id as AttachPoint | null) ?? undefined };
      const point = "changedTouches" in event ? event.changedTouches[0] : event;
      // What lies under the pointer, topmost first: a handle's node, else the first box body or drawn line (a leader is never a target).
      const under = document.elementsFromPoint(point.clientX, point.clientY).flatMap((el): { kind: "node" | "edge"; id: string }[] => {
        const node = el.closest(".react-flow__node");
        if (node) return [{ kind: "node", id: node.getAttribute("data-id") ?? "" }];
        const edge = el.closest(".react-flow__edge");
        const edgeId = edge?.getAttribute("data-id") ?? "";
        return edge && !edgeId.startsWith(LEADER_EDGE_PREFIX) ? [{ kind: "edge", id: edgeId }] : [];
      }).find((hit) => hit.id !== "" && hit.id !== state.fromNode?.id && !hit.id.startsWith(LEADER_END_PREFIX));
      const over = state.toNode?.id ?? (under?.kind === "node" ? under.id : undefined);
      if (over && over !== state.fromNode.id) {
        onConnectEmpty(state.fromNode.id, { kind: "node", id: over }, via);
        return;
      }
      if (under?.kind === "edge") {
        onConnectEmpty(state.fromNode.id, { kind: "edge", id: under.id }, via);
        return;
      }
      const at = flow.current.screenToFlowPosition({ x: point.clientX, y: point.clientY });
      const snap = snapRef.current;
      onConnectEmpty(
        state.fromNode.id,
        { kind: "point", x: snap.on ? snapCoordinate(at.x, snap.size) : Math.round(at.x), y: snap.on ? snapCoordinate(at.y, snap.size) : Math.round(at.y) },
        via,
      );
    },
    [onConnectEmpty, snapRef],
  );

  /**
   * A line's end was dragged to a handle. Only a move to another handle of the same box chooses a point; an end
   * dropped on a different box changes nothing (a line's ends are its connection's elements).
   */
  const handleReconnect = useCallback(
    (previous: Edge, c: Connection) => {
      if (previous.id.startsWith(LEADER_EDGE_PREFIX)) {
        const target = c.target;
        // A leader's end dropped on another box names that box; a drop on its own end or its own note changes nothing.
        if (target && !target.startsWith(LEADER_END_PREFIX) && target !== previous.source && nodes.some((n) => n.id === target)) {
          onLeaderTargetChange?.(previous.id.slice(LEADER_EDGE_PREFIX.length), { kind: "node", id: target });
        }
        return;
      }
      if (!onEdgeAnchorChange) return;
      const forward = c.source === previous.source && c.target === previous.target;
      const swapped = c.source === previous.target && c.target === previous.source;
      if (!forward && !swapped) return;
      const sourceHandle = (forward ? c.sourceHandle : c.targetHandle) as AttachPoint | null;
      const targetHandle = (forward ? c.targetHandle : c.sourceHandle) as AttachPoint | null;
      const change: { sourcePoint?: AttachPoint; targetPoint?: AttachPoint } = {};
      if (sourceHandle && sourceHandle !== previous.sourceHandle) change.sourcePoint = sourceHandle;
      if (targetHandle && targetHandle !== previous.targetHandle) change.targetPoint = targetHandle;
      if (change.sourcePoint || change.targetPoint) onEdgeAnchorChange(previous.id, change);
    },
    [onEdgeAnchorChange, onLeaderTargetChange, nodes],
  );

  /** A leader's end dropped on empty canvas becomes a free end at that position. */
  const handleReconnectEnd = useCallback(
    (event: MouseEvent | TouchEvent, edge: Edge, _handleType: unknown, state: FinalConnectionState) => {
      if (!edge.id.startsWith(LEADER_EDGE_PREFIX) || state.isValid || !flow.current || !onLeaderTargetChange) return;
      const leaderId = edge.id.slice(LEADER_EDGE_PREFIX.length);
      const over = state.toNode?.id;
      if (over && over !== edge.source && !over.startsWith(LEADER_END_PREFIX)) {
        onLeaderTargetChange(leaderId, { kind: "node", id: over });
        return;
      }
      const point = "changedTouches" in event ? event.changedTouches[0] : event;
      const at = flow.current.screenToFlowPosition({ x: point.clientX, y: point.clientY });
      const target: GraphLeaderTarget = { kind: "point", x: Math.round(at.x), y: Math.round(at.y) };
      onLeaderTargetChange(leaderId, target);
    },
    [onLeaderTargetChange],
  );

  const allNodes = useMemo<FlowNode[]>(() => [...flowNodes, ...flowLeaders.ends], [flowNodes, flowLeaders]);

  // Where a line crosses another: the hop path of each line that hops over one (empty when Line hops is off). The lines are the
  // connections (a loop is left out) and the leaders, from the same attach points and vertices they are drawn with.
  const hopPaths = useMemo<Map<string, string>>(() => {
    if (!hopsOn) return new Map();
    const runs: HopLine[] = [];
    for (const e of edges) {
      const from = boxes.get(e.source);
      const to = boxes.get(e.target);
      const anchor = anchors.get(e.id);
      if (!from || !to || !anchor || anchor.loopSlot !== undefined) continue;
      const run = lineRun(from, to, anchor, e);
      const shape = e.lineShape ?? "straight";
      runs.push({ id: e.id, start: run.start, points: e.points ?? [], end: run.end, shape, directions: edgeDirections(from, to, anchor, e.points ?? [], shape) });
    }
    return lineHops([...runs, ...flowLeaders.runs]);
  }, [hopsOn, edges, boxes, anchors, flowLeaders]);

  const allEdges = useMemo<Edge[]>(() => {
    const all = [...flowEdges, ...flowLeaders.lines];
    if (hopPaths.size === 0) return all;
    return all.map((edge) => {
      const hop = hopPaths.get(edge.id.startsWith(LEADER_EDGE_PREFIX) ? edge.id.slice(LEADER_EDGE_PREFIX.length) : edge.id);
      if (hop === undefined) return edge;
      // A plain line becomes a routed one so it can draw its hop path; a routed line keeps its handles and vertices.
      const data = edge.type === "routed" ? (edge.data as RoutedEdgeData) : {
        label: edge.type === "multiline" ? (edge.data as { label?: string } | undefined)?.label : typeof edge.label === "string" ? edge.label : undefined,
        points: [], shape: "straight", editable: false, onChange: () => undefined, grid: () => 0, open: () => undefined,
      } satisfies RoutedEdgeData;
      return { ...edge, type: "routed", label: undefined, data: { ...data, hopPath: hop } };
    });
  }, [flowEdges, flowLeaders, hopPaths]);

  // A change of `centerOn.key` moves the view to the position, keeping the zoom unless it is too small to read. Both wait
  // for every box to be measured: the canvas's own fit on load runs then, and would undo an earlier move. The first move
  // fits the drawing before moving, so the view starts from the fit; it is never repeated, so a later move keeps the
  // person's own zoom.
  const [initialised, setInitialised] = useState(false);
  const fittedForCentre = useRef(false);
  const centerKey = centerOn?.key;
  const latestCenter = useLatest(centerOn);
  useEffect(() => {
    const instance = flow.current;
    if (!initialised || centerKey === undefined || !instance) return undefined;
    let frame = 0;
    const moveWhenMeasured = () => {
      const target = latestCenter.current;
      if (target === undefined) return;
      if (instance.getNodes().some((n) => !n.hidden && instance.getInternalNode(n.id)?.measured.width === undefined)) {
        frame = requestAnimationFrame(moveWhenMeasured);
        return;
      }
      if (!fittedForCentre.current) {
        fittedForCentre.current = true;
        void fitContent(instance, 0);
      }
      void instance.setCenter(target.x, target.y, { zoom: Math.max(instance.getZoom(), 0.75), duration: 200 });
    };
    frame = requestAnimationFrame(moveWhenMeasured);
    return () => cancelAnimationFrame(frame);
  }, [centerKey, latestCenter, initialised, fitContent]);

  // React Flow's own fit on load does not know about labels outside their markers, so a canvas that has any fits itself once, when
  // it is first ready (the fit the person sees is the same one a link to a thread starts from).
  const fittedOnLoad = useRef(false);
  const hasOutsideLabels = labelRects.length > 0;
  useEffect(() => {
    const instance = flow.current;
    if (!initialised || !hasOutsideLabels || fittedOnLoad.current || !instance) return;
    fittedOnLoad.current = true;
    void fitContent(instance, 0);
  }, [initialised, hasOutsideLabels, fitContent]);

  const keyResize = !readOnly && onNodesResize !== undefined && (resizable || nodes.some((n) => n.resizable));
  const keyDelete = !readOnly && onDelete !== undefined;

  /**
   * Handles the keys React Flow does not: Alt+arrow resizes the selected node, Delete or Backspace asks the consumer
   * to delete the selection. Runs before React Flow's key handling so Alt+arrow does not also move the node.
   */
  const handleKey = (event: KeyboardEvent<HTMLDivElement>) => {
    const target = event.target as HTMLElement;
    if (!selection || target.closest("input, textarea, select, [contenteditable='true'], .graph-waypoint")) return;
    const step = RESIZE_KEYS[event.key];
    const resizeable = keyResize && selection.kind === "node" && (nodes.find((n) => n.id === selection.id)?.resizable ?? resizable);
    if (resizeable && event.altKey && step) {
      const node = flow.current?.getNode(selection.id);
      if (!node) return;
      event.preventDefault();
      event.stopPropagation();
      // With snapping on, a key resize steps by the grid and the edge it moves is put on the grid; otherwise the usual small step.
      const grid = snapGrid !== undefined && snapGrid > 0 && snapOn ? snapGrid : 0;
      const stepWidth = grid > 0 ? Math.sign(step.width) * grid : step.width;
      const stepHeight = grid > 0 ? Math.sign(step.height) * grid : step.height;
      const at = boxes.get(selection.id) ?? node.position;
      const base = nodes.find((n) => n.id === selection.id);
      const minWidth = base?.minWidth ?? MIN_WIDTH;
      const minHeight = base?.minHeight ?? MIN_HEIGHT;
      const before = { x: Math.round(at.x), y: Math.round(at.y), width: Math.round(node.width ?? DEFAULT_WIDTH), height: Math.round(node.height ?? DEFAULT_HEIGHT) };
      const resized = {
        ...before,
        width: Math.max(minWidth, before.width + stepWidth),
        height: Math.max(minHeight, before.height + stepHeight),
      };
      const { x, y, width, height } = grid > 0 ? snapResize(before, resized, grid, minWidth, minHeight) : resized;
      setSized((m) => ({
        ...m,
        [selection.id]: { width, height, baseWidth: base?.width ?? DEFAULT_WIDTH, baseHeight: base?.height ?? DEFAULT_HEIGHT },
      }));
      if (grid > 0) setMoved((m) => ({ ...m, [selection.id]: { x, y, baseX: base?.x ?? x, baseY: base?.y ?? y } }));
      onNodesResize?.([{ id: selection.id, x, y, width, height }]);
    } else if (keyDelete && deleteKeyScope === "canvas" && (event.key === "Delete" || event.key === "Backspace")) {
      event.preventDefault();
      onDelete?.(selection);
    }
  };

  const pageDelete = useLatest({ enabled: keyDelete && deleteKeyScope === "page", selection, onDelete });
  useEffect(() => {
    /**
     * The delete key heard anywhere on the page: a plain Delete or Backspace with a selection, outside a text field,
     * dialog or menu. A vertex handle takes the key itself (it removes the vertex), so it is not heard here.
     */
    function onKeyDown(event: globalThis.KeyboardEvent) {
      const current = pageDelete.current;
      if (!current.enabled || !current.selection || event.defaultPrevented || event.isComposing) return;
      if (event.key !== "Delete" && event.key !== "Backspace") return;
      if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
      if (isTextEntryTarget(event.target) || overlayIsOpen()) return;
      if (event.target instanceof HTMLElement && event.target.closest(".graph-waypoint")) return;
      event.preventDefault();
      current.onDelete?.(current.selection);
    }
    document.addEventListener("keydown", onKeyDown, true);
    return () => document.removeEventListener("keydown", onKeyDown, true);
  }, [pageDelete]);

  const dropEnabled = onDropItem !== undefined && !readOnly;
  const allowDrop = (event: DragEvent) => {
    if (!dropEnabled || !event.dataTransfer.types.includes(GRAPH_DROP_MIME)) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
  };
  const dropItem = (event: DragEvent) => {
    if (!dropEnabled) return;
    const payload = event.dataTransfer.getData(GRAPH_DROP_MIME);
    if (!payload || !flow.current) return;
    event.preventDefault();
    onDropItem?.(payload, flow.current.screenToFlowPosition({ x: event.clientX, y: event.clientY }));
  };

  return (
    <div
      ref={wrapperRef} role="group" aria-label={ariaLabel} aria-describedby={helpId} style={{ height }}
      onDragOver={allowDrop} onDrop={dropItem} onKeyDownCapture={handleKey}
      onPointerMoveCapture={tracking ? trackPointer : undefined}
      onPointerLeave={tracking ? clearNear : undefined}
      onPointerDownCapture={(event) => {
        if (tracking) trackPointer(event);
        if (snapGrid !== undefined && (event.target as HTMLElement).closest(".react-flow__node, .react-flow__resize-control")) setGesture(true);
      }}
    >
      <span id={helpId} className="sr-only">
        {text.keyboardHelp}
        {keyResize ? ` ${text.keyboardResizeHelp}` : ""}
        {keyDelete ? ` ${text.keyboardDeleteHelp}` : ""}
        {snapGrid !== undefined && snapOn ? ` ${text.keyboardSnapHelp}` : ""}
      </span>
      <ReactFlow
        className={["graph-canvas", attachPointVisibility === "near" ? "graph-attach-near" : "", readOnly ? "graph-canvas-readonly" : "", commenting ? "graph-canvas-comment" : ""].filter(Boolean).join(" ")}
        nodes={allNodes}
        edges={allEdges}
        nodeTypes={NODE_TYPES}
        edgeTypes={EDGE_TYPES}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onConnect={handleConnect}
        onConnectEnd={handleConnectEnd}
        onReconnect={handleReconnect}
        onReconnectEnd={handleReconnectEnd}
        onPaneClick={(event) => {
          if (!flow.current) return;
          const at = flow.current.screenToFlowPosition({ x: event.clientX, y: event.clientY });
          if (commenting) onCanvasPoint?.(at, { kind: "none" });
          else {
            onBackgroundClick?.();
            if (!readOnly) onCanvasClick?.(at);
          }
        }}
        onNodeClick={(event, node) => {
          if (!commenting || !flow.current || node.type !== "graph") return;
          onCanvasPoint?.(flow.current.screenToFlowPosition({ x: event.clientX, y: event.clientY }), { kind: "node", id: node.id });
        }}
        onEdgeClick={(event, edge) => {
          if (!commenting || !flow.current || edge.id.startsWith(LEADER_EDGE_PREFIX)) return;
          onCanvasPoint?.(flow.current.screenToFlowPosition({ x: event.clientX, y: event.clientY }), { kind: "edge", id: edge.id });
        }}
        edgesReconnectable={!readOnly && !commenting && (onEdgeAnchorChange !== undefined || onLeaderTargetChange !== undefined)}
        onNodeDoubleClick={(_event, node) => onNodeOpen?.(node.id)}
        onEdgeDoubleClick={(_event, edge) => { if (!edge.id.startsWith(LEADER_EDGE_PREFIX)) onEdgeOpen?.(edge.id); }}
        onInit={(instance) => { flow.current = instance; setInitialised(true); }}
        nodesDraggable={!readOnly && !commenting}
        nodesConnectable={!readOnly && !commenting}
        nodesFocusable
        edgesFocusable
        elementsSelectable
        multiSelectionKeyCode={null}
        // Selection is single, so React Flow's Shift box selection is off: it also turned any press on a node made while Shift
        // was held into a selection rectangle, which blocked the drag that Shift (the invert key of Snap to grid) is held for.
        selectionKeyCode={null}
        deleteKeyCode={null}
        snapToGrid={snapping}
        snapGrid={snapGrid !== undefined && snapGrid > 0 ? [snapGrid, snapGrid] : undefined}
        connectionMode={ConnectionMode.Loose}
        fitView={!hasOutsideLabels}
        fitViewOptions={{ maxZoom: fitMaxZoom, padding: FIT_PADDING }}
        minZoom={0.1}
        maxZoom={2}
      >
        {snapGrid === undefined ? <Background /> : snapping && <Background gap={snapGrid} />}
        <Controls showInteractive={false} />
        <LeaderMarkerDefs ids={markerIds} />
        {renderPin && pinPlaces.length > 0 && (
          <PinLayer
            places={pinPlaces} renderPin={renderPin} renderCluster={renderCluster}
            onMove={onPinMove ? (pinId, at) => onPinMove(pinId, at, anchorAt(at)) : undefined}
          />
        )}
      </ReactFlow>
    </div>
  );
}
