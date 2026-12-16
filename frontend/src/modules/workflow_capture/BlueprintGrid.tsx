/**
 * Module: modules/workflow_capture/BlueprintGrid
 *
 * A service blueprint on screen: stage names across the top, lane names down the side, the three lines, the connections
 * and each step as a button in its cell.
 *
 * Responsibilities:
 * - Draw what `blueprintLayout.layout` places, so the screen shows what a downloaded picture shows.
 * - Select a stage, lane or step; move a selected step with the arrow keys or by dragging it to another cell; remove it
 *   with Delete. Each is a button marked `data-element="<kind>:<id>"`, which the editor that opens on it anchors to.
 * - Report that the view moved (a scroll of the box or a zoom change), so an editor open on a cell can close.
 * - Zoom (`blueprintZoom`): the keys + - 0 and F, a pinch (the Control-wheel event of Chrome, Edge and Firefox, the gesture
 *   events of Safari) and the `controls` handle that the view's toolbar calls; it reports each zoom through
 *   `onZoomChange`. A two-finger swipe scrolls the grid's own box, which is as tall as the window allows and scrolls inside
 *   itself.
 *
 * Design decisions:
 * - The implicit stage and lane ("No stage", "No lane") are drawn muted and in italics, with a tooltip saying what they are;
 *   they are not stored, so they are not buttons and cannot be selected, but a step can be dropped on them.
 * - Every stage, lane and step is a button, reached with Tab in reading order, so the grid needs no pointer. The arrow
 *   keys move a step only once it is selected; before that they scroll as usual.
 * - A moved step keeps the focus although its button is placed elsewhere.
 * - Connections are drawn for the eye; the selection panel lists them in words.
 * - The zoom buttons are not drawn here: the view puts them on its toolbar beside Add and Export, and drives the zoom
 *   through the `controls` handle, because the box's size and the point kept under the pointer belong to the grid.
 * - Zoom scales the whole grid with a transform inside a box of the scaled size, so cells, text and lines keep their
 *   proportions and the text wraps as laid out; a drop reads the pointer in the grid's own units. The box's height does not
 *   depend on the zoom, so zooming never moves the page below.
 *
 * External dependencies: `blueprintLayout`, `blueprintZoom`, `blueprint.css`, `useFillViewportHeight`.
 */
import {
  Fragment, useCallback, useEffect, useId, useImperativeHandle, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type DragEvent, type KeyboardEvent, type ReactNode, type Ref,
} from "react";

import { useFillViewportHeight } from "../../hooks/useFillViewportHeight";
import { useLatest } from "../../hooks/useLatest";
import { Tooltip } from "../../components/Tooltip";
import "./blueprint.css";
import { blueprintContent, HEADER_WIDTH, layout, LABEL_SIZE, LABEL_STEP, LINE_NAME_SIZE, LINE_NAME_STEP, STAGE_HEIGHT, type Layout } from "./blueprintLayout";
import { blueprintMarkerScale } from "./childPeekScale";
import { clampZoom, fitZoom, pinchZoom, scrollToKeepPoint, stepZoom } from "./blueprintZoom";
import { WORKFLOW_HELP } from "./help";
import type { LineNames, WorkflowContent } from "./types";

export type Direction = "up" | "down" | "left" | "right";

/** What the view's toolbar calls to zoom the grid. */
export interface BlueprintZoomControls {
  zoomIn: () => void;
  zoomOut: () => void;
  /** Returns to 100%. */
  reset: () => void;
  /** Zooms out until the whole grid is in view. */
  fit: () => void;
}

export interface BlueprintSelection {
  kind: "step" | "lane" | "stage";
  id: string;
}

const DRAG_TYPE = "application/x-blueprint-step";
/** The room around the grid inside its box, and the width of a scrollbar kept free so the grid's height never adds one. */
const BOX_PAD = 12;
const SCROLLBAR = 16;
/** The shortest the box is, and the share of the window's height it is at least, so the grid is worked on at a useful size. */
const BOX_MIN_HEIGHT = 420;
const BOX_MIN_SHARE = 0.7;
/** Safari's pinch gesture: its own event with a scale since the gesture began. */
type GestureEvent = Event & { scale: number };
const ARROWS: Record<string, Direction> = { ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right" };
/** The stroke of the grid and connections, the same as a downloaded picture's. */
const INK = "#64748b";

/** The head of a connection whose last segment is horizontal or vertical. */
function arrowPoints(points: readonly [number, number][]): string {
  const [x, y] = points[points.length - 1];
  const [fromX, fromY] = points[points.length - 2];
  const across = Math.sign(x - fromX);
  const down = Math.sign(y - fromY);
  return `${x},${y} ${x - 8 * across - 4 * down},${y - 8 * down - 4 * across} ${x - 8 * across + 4 * down},${y - 8 * down + 4 * across}`;
}

function Lines({ drawn }: { drawn: Layout }) {
  return (
    <svg className="blueprint__layer" width={drawn.width} height={drawn.height} aria-hidden="true">
      <line x1={0} y1={STAGE_HEIGHT} x2={drawn.width} y2={STAGE_HEIGHT} stroke={INK} />
      <line x1={HEADER_WIDTH} y1={0} x2={HEADER_WIDTH} y2={drawn.height} stroke={INK} />
      {drawn.stages.map((stage) => (
        <line key={stage.id} x1={stage.x + stage.width} y1={0} x2={stage.x + stage.width} y2={drawn.height} stroke="var(--color-border)" />
      ))}
      {drawn.lanes.map((lane) => (
        <line key={lane.id} x1={0} y1={lane.y + lane.height} x2={drawn.width} y2={lane.y + lane.height} stroke="var(--color-border)" />
      ))}
      {drawn.lines.map((line, index) => (
        <g key={`${index}-${line.name}`}>
          <line x1={0} y1={line.y} x2={drawn.width} y2={line.y} stroke={INK} strokeWidth={1.5} strokeDasharray="8 5" />
          {line.box && (
            <text className="blueprint__line-name" textAnchor={line.anchor}>
              {line.lines.map((text, number) => (
                <tspan key={number} x={line.x} y={(line.box?.y ?? 0) + LINE_NAME_SIZE + number * LINE_NAME_STEP}>{text}</tspan>
              ))}
            </text>
          )}
        </g>
      ))}
      {drawn.flows.map((flow) => (
        <g key={flow.id} data-flow={flow.id}>
          <polyline
            points={flow.points.map((point) => point.join(",")).join(" ")} fill="none" stroke={INK} strokeWidth={1.5}
            strokeDasharray={flow.dash ?? undefined}
          />
          {flow.arrow && <polygon points={arrowPoints(flow.points)} fill={INK} />}
        </g>
      ))}
    </svg>
  );
}

/** The words on connections, above the steps. A text cut short with an ellipsis shows its whole text as a tooltip. */
function FlowWords({ drawn }: { drawn: Layout }) {
  return (
    <svg className="blueprint__layer" width={drawn.width} height={drawn.height} aria-hidden="true">
      {drawn.flows.filter((flow) => flow.label.length > 0).map((flow) => (
        <text
          key={flow.id} textAnchor={flow.label_anchor}
          style={flow.label_full === flow.label.join(" ") ? undefined : { pointerEvents: "all" }}
        >
          {flow.label_full !== flow.label.join(" ") && <title>{flow.label_full}</title>}
          {flow.label.map((line, number) => (
            <tspan key={number} x={flow.label_x} y={flow.label_y + LABEL_SIZE + number * LABEL_STEP}>{line}</tspan>
          ))}
        </text>
      ))}
    </svg>
  );
}

/** The name of the implicit stage or lane: muted, with a tooltip that says what it is and how to give a step a real one. */
function ImplicitHeader({ kind, lines, box }: { kind: "stage" | "lane"; lines: readonly string[]; box: { left: number; top: number; width: number; height: number } }) {
  const help = WORKFLOW_HELP[kind === "stage" ? "blueprintNoStage" : "blueprintNoLane"];
  return (
    <Tooltip label={help} wrap style={{ position: "absolute", left: box.left, top: box.top, width: box.width, height: box.height, display: "block" }}>
      <div
        className={`blueprint__item blueprint__${kind} blueprint__implicit`} tabIndex={0} role="group"
        data-implicit={kind} aria-label={`${lines.join(" ")}. ${help}`}
      >
        {lines.map((line, number) => <span key={number}>{line} </span>)}
      </div>
    </Tooltip>
  );
}

/**
 * @param content The workflow's content: its lanes grouped by area, its stages and its top-level steps.
 * @param markers The words that mark each step, by step id.
 * @param codes Each stored step's code as the viewer sees it.
 * @param label The grid's accessible name.
 * @param words The words written on a lane, by lane id; its name where omitted.
 * @param lineNames Where the names of the lines are written; the header column when omitted.
 * @param controls Receives the handle the toolbar zooms with.
 * @param onZoomChange Called with the zoom, 1 for the grid's own size, whenever it changes.
 * @param peek Draws a step's child step control, placed on the corner of its card; omit for none.
 */
export function BlueprintGrid({
  content, markers, codes, selection, editable, label, words, lineNames = "header", controls, onZoomChange, onSelect, onMove,
  onPlace, onRemove, peek,
}: {
  content: WorkflowContent;
  markers: Readonly<Record<string, readonly string[]>>;
  codes: Readonly<Record<string, string>>;
  selection: BlueprintSelection | null;
  editable: boolean;
  label: string;
  words?: ReadonlyMap<string, string>;
  lineNames?: LineNames;
  controls?: Ref<BlueprintZoomControls>;
  onZoomChange?: (zoom: number) => void;
  onSelect: (selection: BlueprintSelection | null) => void;
  onMove: (stepId: string, direction: Direction) => void;
  onPlace: (stepId: string, laneId: string, stageId: string) => void;
  onRemove: (stepId: string) => void;
  peek?: (stepId: string, place: { className: string; style: CSSProperties }) => ReactNode;
}) {
  const input = useMemo(() => blueprintContent(content, words, lineNames), [content, words, lineNames]);
  const drawn = useMemo(() => layout(input, markers), [input, markers]);
  const buttons = useRef(new Map<string, HTMLButtonElement>());
  const refocus = useRef<string | null>(null);
  const surface = useRef<HTMLDivElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const idPrefix = useId();
  const [boxElement, setBoxElement] = useState<HTMLDivElement | null>(null);
  const boxRef = useCallback((element: HTMLDivElement | null) => { scroller.current = element; setBoxElement(element); }, []);
  const [zoom, setZoom] = useState(1);
  /** The scale of a child step marker at this zoom, or null where none is offered. */
  const markerScale = blueprintMarkerScale(zoom);
  const zoomNow = useRef(1);
  const zoomReported = useLatest(onZoomChange);
  // The grid point that stays under the pointer through a zoom change, applied once the new size is drawn.
  const keep = useRef<{ x: number; y: number; px: number; py: number } | null>(null);

  useLayoutEffect(() => {
    if (refocus.current === null) return;
    buttons.current.get(refocus.current)?.focus();
    refocus.current = null;
  }, [drawn]);

  const available = useFillViewportHeight(boxElement, BOX_MIN_HEIGHT, 16, BOX_MIN_SHARE);
  const boxHeight = Math.min(available, drawn.height + 2 * BOX_PAD + SCROLLBAR);

  /** Zooms to `next`, keeping the grid point under `at` (a screen point; the middle of the box when omitted) where it is. */
  const zoomTo = useCallback((next: number, at?: { x: number; y: number }) => {
    const box = scroller.current;
    const grid = surface.current;
    const clamped = clampZoom(next);
    if (!box || !grid || clamped === zoomNow.current) return;
    const view = box.getBoundingClientRect();
    const x = at?.x ?? view.left + view.width / 2;
    const y = at?.y ?? view.top + view.height / 2;
    const rect = grid.getBoundingClientRect();
    keep.current = { x, y, px: (x - rect.left) / zoomNow.current, py: (y - rect.top) / zoomNow.current };
    zoomNow.current = clamped;
    setZoom(clamped);
  }, []);

  useLayoutEffect(() => {
    const box = scroller.current;
    const grid = surface.current;
    const point = keep.current;
    keep.current = null;
    if (!box || !grid || !point) return;
    const rect = grid.getBoundingClientRect();
    box.scrollLeft += scrollToKeepPoint(rect.left, point.x, point.px, zoom);
    box.scrollTop += scrollToKeepPoint(rect.top, point.y, point.py, zoom);
  }, [zoom]);

  const fit = useCallback(() => {
    const box = scroller.current;
    if (!box) return;
    zoomTo(fitZoom(drawn.width, drawn.height, box.clientWidth - 2 * BOX_PAD, box.clientHeight - 2 * BOX_PAD));
    // A fit shows the whole grid from its corner, whatever point a zoom would otherwise keep in place.
    keep.current = null;
    box.scrollTo({ left: 0, top: 0 });
  }, [drawn.width, drawn.height, zoomTo]);
  const fitLatest = useLatest(fit);

  useImperativeHandle(controls, () => ({
    zoomIn: () => zoomTo(stepZoom(zoomNow.current, 1)),
    zoomOut: () => zoomTo(stepZoom(zoomNow.current, -1)),
    reset: () => zoomTo(1),
    fit: () => fitLatest.current(),
  }), [zoomTo, fitLatest]);

  useEffect(() => { zoomReported.current?.(zoom); }, [zoom, zoomReported]);

  // A pinch is a wheel event with the Control key (browsers send it so), which also zooms the page unless it is cancelled,
  // so the listener is native and not passive. Safari sends gesture events instead of that wheel event.
  useEffect(() => {
    const box = scroller.current;
    if (!box) return undefined;
    let began = 1;
    const onWheel = (event: WheelEvent) => {
      if (!event.ctrlKey) return;
      event.preventDefault();
      zoomTo(pinchZoom(zoomNow.current, event.deltaY), { x: event.clientX, y: event.clientY });
    };
    const onGestureStart = (event: Event) => { event.preventDefault(); began = zoomNow.current; };
    const onGestureChange = (event: Event) => {
      event.preventDefault();
      const rect = box.getBoundingClientRect();
      zoomTo(began * (event as GestureEvent).scale, { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 });
    };
    box.addEventListener("wheel", onWheel, { passive: false });
    box.addEventListener("gesturestart", onGestureStart);
    box.addEventListener("gesturechange", onGestureChange);
    return () => {
      box.removeEventListener("wheel", onWheel);
      box.removeEventListener("gesturestart", onGestureStart);
      box.removeEventListener("gesturechange", onGestureChange);
    };
  }, [zoomTo]);

  function zoomKeys(event: KeyboardEvent<HTMLDivElement>) {
    // A key typed in a pop-over opened from a step is React-bubbled here through its portal; it is not a zoom key.
    if (!event.currentTarget.contains(event.target as Node)) return;
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.key === "+" || event.key === "=") zoomTo(stepZoom(zoomNow.current, 1));
    else if (event.key === "-" || event.key === "_") zoomTo(stepZoom(zoomNow.current, -1));
    else if (event.key === "0") zoomTo(1);
    else if (event.key === "f" || event.key === "F") fitLatest.current();
    else return;
    event.preventDefault();
  }

  const steps = new Map(input.steps.map((step) => [step.id, step]));
  const laneName = new Map(input.lanes.map((lane) => [lane.id, lane.name]));
  const stageName = new Map(input.stages.map((stage) => [stage.id, stage.name]));
  const pressed = (kind: BlueprintSelection["kind"], id: string) => selection?.kind === kind && selection.id === id;

  function keys(event: KeyboardEvent<HTMLButtonElement>, stepId: string) {
    if (event.key === "Escape") {
      onSelect(null);
      return;
    }
    if (!editable || !pressed("step", stepId)) return;
    const direction = ARROWS[event.key];
    if (direction) {
      event.preventDefault();
      refocus.current = stepId;
      onMove(stepId, direction);
    } else if (event.key === "Delete" || event.key === "Backspace") {
      event.preventDefault();
      onRemove(stepId);
    }
  }

  const dragging = (event: DragEvent) => editable && event.dataTransfer.types.includes(DRAG_TYPE);

  function drop(event: DragEvent<HTMLDivElement>) {
    if (!dragging(event) || !surface.current) return;
    event.preventDefault();
    const box = surface.current.getBoundingClientRect();
    const x = (event.clientX - box.left) / zoom;
    const y = (event.clientY - box.top) / zoom;
    const lane = drawn.lanes.find((l) => y >= l.y && y < l.y + l.height);
    const stage = drawn.stages.find((s) => x >= s.x && x < s.x + s.width);
    const stepId = event.dataTransfer.getData(DRAG_TYPE);
    if (lane && stage && steps.has(stepId)) {
      onPlace(stepId, lane.id, stage.id);
      onSelect({ kind: "step", id: stepId });
    }
  }

  return (
    <div className="blueprint-frame">
      <div
        ref={boxRef} className="blueprint-scroll" role="group" aria-label={label} onKeyDown={zoomKeys}
        style={{ height: boxHeight, padding: BOX_PAD }}
      >
        <div className="blueprint-sizer" style={{ width: drawn.width * zoom, height: drawn.height * zoom }}>
          <div
            ref={surface} className="blueprint" style={{ width: drawn.width, height: drawn.height, transform: `scale(${zoom})` }}
            onDragOver={(event) => { if (dragging(event)) event.preventDefault(); }}
            onDrop={drop}
          >
            <Lines drawn={drawn} />
            {drawn.stages.map((stage) => (stage.implicit ? (
              <ImplicitHeader
                key={stage.id} kind="stage" lines={stage.lines}
                box={{ left: stage.x + 2, top: 2, width: stage.width - 4, height: STAGE_HEIGHT - 4 }}
              />
            ) : (
              <button
                key={stage.id} type="button" className="blueprint__item blueprint__stage" data-element={`stage:${stage.id}`}
                style={{ left: stage.x + 2, top: 2, width: stage.width - 4, height: STAGE_HEIGHT - 4 }}
                aria-label={`Stage ${stage.lines.join(" ")}`} aria-describedby={stage.lines.join(" ") !== stageName.get(stage.id) ? `${idPrefix}-stage-${stage.id}` : undefined}
                aria-pressed={pressed("stage", stage.id)}
                onClick={() => onSelect({ kind: "stage", id: stage.id })}
              >
                {stage.lines.map((line, number) => <span key={number}>{line} </span>)}
              </button>
            )))}
            {drawn.lanes.map((lane) => (lane.implicit ? (
              <ImplicitHeader
                key={lane.id} kind="lane" lines={lane.lines}
                box={{ left: 0, top: lane.y + 1, width: HEADER_WIDTH - 2, height: lane.height - 2 }}
              />
            ) : (
              <button
                key={lane.id} type="button" className="blueprint__item blueprint__lane" data-element={`lane:${lane.id}`}
                style={{ left: 0, top: lane.y + 1, width: HEADER_WIDTH - 2, height: lane.height - 2 }}
                aria-label={`Lane ${lane.lines.join(" ")}`} aria-describedby={lane.lines.join(" ") !== laneName.get(lane.id) ? `${idPrefix}-lane-${lane.id}` : undefined}
                aria-pressed={pressed("lane", lane.id)}
                onClick={() => onSelect({ kind: "lane", id: lane.id })}
              >
                {lane.lines.map((line, number) => <span key={number}>{line} </span>)}
              </button>
            )))}
            {drawn.steps.map((box) => {
              const step = steps.get(box.id);
              if (!step) return null;
              const words = markers[box.id] ?? [];
              // The accessible name starts with the words as drawn (a long name is cut to fit the box), so what is read out
              // contains what is seen; the whole name follows as the description.
              const drawnName = box.lines.join(" ");
              const name = [
                `${codes[box.id] ? `${codes[box.id]} ` : ""}${[drawnName, ...box.marker_lines].join(" ")}`,
                laneName.has(step.lane_id ?? "") ? `${laneName.get(step.lane_id ?? "")} lane` : "no lane",
                stageName.has(step.stage_id ?? "") ? `${stageName.get(step.stage_id ?? "")} stage` : "no stage",
                ...((step.children ?? 0) > 0 ? [`${step.children} child ${step.children === 1 ? "step" : "steps"}`] : []),
              ].join(", ");
              const describedBy = drawnName !== step.name || words.length > 0 ? `${idPrefix}-${box.id}` : undefined;
              return (
                <Fragment key={box.id}>
                  <button
                    type="button" className="blueprint__item blueprint__step" data-element={`step:${box.id}`}
                    ref={(element) => { if (element) buttons.current.set(box.id, element); else buttons.current.delete(box.id); }}
                    style={{ left: box.x, top: box.y, width: box.width, height: box.height }}
                    aria-label={name} aria-describedby={describedBy} aria-pressed={pressed("step", box.id)} draggable={editable}
                    onClick={() => onSelect({ kind: "step", id: box.id })}
                    onKeyDown={(event) => keys(event, box.id)}
                    onDragStart={(event) => {
                      event.dataTransfer.setData(DRAG_TYPE, box.id);
                      event.dataTransfer.effectAllowed = "move";
                    }}
                  >
                    {/* Each drawn line ends in a space, so the button's text reads as words rather than joined lines. */}
                    {box.lines.map((line, number) => <span key={number}>{line} </span>)}
                    {box.marker_lines.map((line, number) => (
                      <span key={`marker-${number}`} className={number === 0 ? "blueprint__marker blueprint__marker--first" : "blueprint__marker"}>{line} </span>
                    ))}
                  </button>
                  {markerScale !== null && peek?.(box.id, { className: "child-peek--on-grid", style: { left: box.x + box.width, top: box.y, "--graph-pin-scale": markerScale } as CSSProperties })}
                </Fragment>
              );
            })}
            <FlowWords drawn={drawn} />
            {/* A stage or lane name cut to fit its cell is read in full as the button's description. */}
            {drawn.stages.filter((stage) => !stage.implicit && stage.lines.join(" ") !== stageName.get(stage.id)).map((stage) => (
              <span key={stage.id} id={`${idPrefix}-stage-${stage.id}`} hidden>{stageName.get(stage.id)}</span>
            ))}
            {drawn.lanes.filter((lane) => !lane.implicit && lane.lines.join(" ") !== laneName.get(lane.id)).map((lane) => (
              <span key={lane.id} id={`${idPrefix}-lane-${lane.id}`} hidden>{laneName.get(lane.id)}</span>
            ))}
            {drawn.steps.map((box) => {
              const step = steps.get(box.id);
              const words = markers[box.id] ?? [];
              if (!step || (box.lines.join(" ") === step.name && words.length === 0)) return null;
              return <span key={box.id} id={`${idPrefix}-${box.id}`} hidden>{[`${codes[box.id] ? `${codes[box.id]} ` : ""}${step.name}`, ...words].join(", ")}</span>;
            })}
          </div>
        </div>
      </div>
    </div>
  );
}
