/**
 * Module: modules/workflow_capture/BlueprintGrid
 *
 * A service blueprint on screen: stage names across the top, lane names down the side, the three lines, the connections
 * and each step as a button in its cell.
 *
 * Responsibilities:
 * - Draw what `blueprintLayout.layout` places, so the screen shows what a downloaded picture shows.
 * - Select a stage, lane or step; move a selected step with the arrow keys or by dragging it to another cell; remove it
 *   with Delete.
 *
 * Design decisions:
 * - Every stage, lane and step is a button, reached with Tab in reading order, so the grid needs no pointer. The arrow
 *   keys move a step only once it is selected; before that they scroll as usual.
 * - A moved step keeps the focus although its button is placed elsewhere.
 * - Connections are drawn for the eye; the selection panel lists them in words.
 *
 * External dependencies: `blueprintLayout`, `blueprint.css`.
 */
import { useLayoutEffect, useMemo, useRef, type DragEvent, type KeyboardEvent } from "react";

import "./blueprint.css";
import type { BlueprintModel, Direction } from "./blueprintModel";
import { HEADER_WIDTH, layout, MARKER_LINE, STAGE_HEIGHT, type Layout } from "./blueprintLayout";

export interface BlueprintSelection {
  kind: "step" | "lane" | "stage";
  id: string;
}

const DRAG_TYPE = "application/x-blueprint-step";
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
      {drawn.lines.map((line) => (
        <g key={line.name}>
          <line x1={0} y1={line.y} x2={drawn.width} y2={line.y} stroke={INK} strokeWidth={1.5} strokeDasharray="8 5" />
          <text className="blueprint__line-name" x={drawn.width - 4} y={line.y - 4} textAnchor="end">{line.name}</text>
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

/** The words on connections, above the steps. */
function FlowWords({ drawn }: { drawn: Layout }) {
  return (
    <svg className="blueprint__layer" width={drawn.width} height={drawn.height} aria-hidden="true">
      {drawn.flows.filter((flow) => flow.label.length > 0).map((flow) => (
        <text key={flow.id} textAnchor="middle">
          {flow.label.map((line, number) => (
            <tspan key={number} x={flow.label_x} y={flow.label_y - 4 - (flow.label.length - 1 - number) * MARKER_LINE - 2}>{line}</tspan>
          ))}
        </text>
      ))}
    </svg>
  );
}

/**
 * @param model The blueprint shown.
 * @param markers The words that mark each step, by step id.
 * @param codes Each stored step's code as the viewer sees it.
 * @param label The grid's accessible name.
 * @param keyOf A key for an item that stays the same when a save gives it its real id, so focus is kept.
 * @param laneLabelOf The words written on a lane; its name where omitted.
 */
export function BlueprintGrid({
  model, markers, codes, selection, editable, label, keyOf = (id) => id, laneLabelOf, onSelect, onMove, onPlace, onRemove,
}: {
  model: BlueprintModel;
  markers: Readonly<Record<string, readonly string[]>>;
  codes: Readonly<Record<string, string>>;
  selection: BlueprintSelection | null;
  editable: boolean;
  label: string;
  keyOf?: (id: string) => string;
  laneLabelOf?: (lane: BlueprintModel["lanes"][number]) => string;
  onSelect: (selection: BlueprintSelection | null) => void;
  onMove: (stepId: string, direction: Direction) => void;
  onPlace: (stepId: string, laneId: string, stageId: string) => void;
  onRemove: (stepId: string) => void;
}) {
  const lanes = useMemo(
    () => (laneLabelOf ? model.lanes.map((lane) => ({ ...lane, name: laneLabelOf(lane) })) : model.lanes),
    [model.lanes, laneLabelOf],
  );
  const drawn = useMemo(() => layout({
    lanes,
    stages: model.stages,
    steps: model.steps.map((s) => ({ id: s.id, name: s.name, lane_id: s.laneId, stage_id: s.stageId })),
    flows: model.flows.map((f) => ({
      id: f.id, source_step_id: f.sourceId, target_step_id: f.targetId, flow_kind: f.kind, label: f.label,
    })),
  }, markers), [lanes, model, markers]);
  const buttons = useRef(new Map<string, HTMLButtonElement>());
  const refocus = useRef<string | null>(null);
  const surface = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    if (refocus.current === null) return;
    buttons.current.get(refocus.current)?.focus();
    refocus.current = null;
  }, [drawn]);

  const steps = new Map(model.steps.map((step) => [step.id, step]));
  const laneName = new Map(lanes.map((lane) => [lane.id, lane.name]));
  const stageName = new Map(model.stages.map((stage) => [stage.id, stage.name]));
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
    const x = event.clientX - box.left;
    const y = event.clientY - box.top;
    const lane = drawn.lanes.find((l) => y >= l.y && y < l.y + l.height);
    const stage = drawn.stages.find((s) => x >= s.x && x < s.x + s.width);
    const stepId = event.dataTransfer.getData(DRAG_TYPE);
    if (lane && stage && steps.has(stepId)) {
      onPlace(stepId, lane.id, stage.id);
      onSelect({ kind: "step", id: stepId });
    }
  }

  return (
    <div className="blueprint-scroll" role="group" aria-label={label}>
      <div
        ref={surface} className="blueprint" style={{ width: drawn.width, height: drawn.height }}
        onDragOver={(event) => { if (dragging(event)) event.preventDefault(); }}
        onDrop={drop}
      >
        <Lines drawn={drawn} />
        {drawn.stages.map((stage) => (
          <button
            key={keyOf(stage.id)} type="button" className="blueprint__item blueprint__stage"
            style={{ left: stage.x + 2, top: 2, width: stage.width - 4, height: STAGE_HEIGHT - 4 }}
            aria-label={`Stage ${stageName.get(stage.id)}`} aria-pressed={pressed("stage", stage.id)}
            onClick={() => onSelect({ kind: "stage", id: stage.id })}
          >
            {stage.lines.map((line, number) => <span key={number}>{line} </span>)}
          </button>
        ))}
        {drawn.lanes.map((lane) => (
          <button
            key={keyOf(lane.id)} type="button" className="blueprint__item blueprint__lane"
            style={{ left: 0, top: lane.y + 1, width: HEADER_WIDTH - 2, height: lane.height - 2 }}
            aria-label={`Lane ${laneName.get(lane.id)}`} aria-pressed={pressed("lane", lane.id)}
            onClick={() => onSelect({ kind: "lane", id: lane.id })}
          >
            {lane.lines.map((line, number) => <span key={number}>{line} </span>)}
          </button>
        ))}
        {drawn.steps.map((box) => {
          const step = steps.get(box.id);
          if (!step) return null;
          const words = markers[box.id] ?? [];
          // The markers follow the step's name, as drawn, so the visible words are part of the accessible name.
          const name = [
            `${codes[box.id] ? `${codes[box.id]} ` : ""}${step.name}`,
            ...(words.length > 0 ? [words.join(", ")] : []),
            `${laneName.get(step.laneId ?? "")} lane`,
            `${stageName.get(step.stageId ?? "")} stage`,
          ].join(", ");
          return (
            <button
              key={keyOf(box.id)} type="button" className="blueprint__item blueprint__step"
              ref={(element) => { if (element) buttons.current.set(box.id, element); else buttons.current.delete(box.id); }}
              style={{ left: box.x, top: box.y, width: box.width, height: box.height }}
              aria-label={name} aria-pressed={pressed("step", box.id)} draggable={editable}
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
          );
        })}
        <FlowWords drawn={drawn} />
      </div>
    </div>
  );
}
