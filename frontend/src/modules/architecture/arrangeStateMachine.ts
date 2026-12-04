/**
 * Module: modules/architecture/arrangeStateMachine
 *
 * Automatic placement of a state machine diagram's layout (`diagramArrange` does the placing; this maps the layout to it and
 * back).
 * - Each nesting level is arranged from the transitions between its states, innermost first; a state that holds others is sized
 *   to hold them (padding and name strip from `stateShapes`). A transition between states in different frames counts at the
 *   level where its two ends are siblings. The arrangement keeps the top left corner the top level had.
 * - A marker (initial, final, choice and so on) is arranged at the size it is drawn at, including a label drawn beside it, and
 *   the stored box is set back from its drawn frame (`markerFrame`).
 * - Notes follow the states and transitions they point at; every transition's attach points and vertices (and every note
 *   leader's) return to Automatic, keeping each transition's own shape.
 * Pure functions with no React.
 */
import { arrange, type ArrangeDirection, type ArrangeFrame } from "./diagramArrange";
import { arrangeNotes, leaderRoutesSet, type Shift } from "./diagramArrangeNotes";
import { leaderOf } from "./noteModel";
import { isMarkerKind, type StateBox, type StateMachineLayout } from "./stateMachineModel";
import { COMPOSITE_HEADER_HEIGHT, COMPOSITE_PADDING, markerFrame, STATE_DEFAULT_SIZE } from "./stateShapes";
import { besideLabel } from "./symbolLabelLayout";
import type { ArchitectureState, StateMachineModel } from "./types";

/**
 * @param layout The drawing.
 * @returns How many transition routes and note leaders have a chosen attach point or vertices, which an arrangement discards.
 */
export function stateRoutesSet(layout: StateMachineLayout): number {
  const set = layout.points.filter((p) => p.source_point !== null || p.target_point !== null || p.points.length > 0).length;
  return set + leaderRoutesSet(layout.notes);
}

/** The area a state occupies including what is drawn beside it (a marker's outside label), in canvas units. */
function occupied(state: ArchitectureState | undefined, box: StateBox): ArrangeFrame {
  if (!state || !isMarkerKind(state.kind)) return { x: box.x, y: box.y, width: box.width, height: box.height };
  const frame = markerFrame(state.kind, box, state.label, state.label_position);
  const beside = state.label_position === "inside" ? null : besideLabel(state.label, state.label_position, frame.width, frame.height);
  if (!beside) return frame;
  const left = Math.min(frame.x, frame.x + beside.x);
  const top = Math.min(frame.y, frame.y + beside.y);
  const right = Math.max(frame.x + frame.width, frame.x + beside.x + beside.width);
  const bottom = Math.max(frame.y + frame.height, frame.y + beside.y + beside.height);
  return { x: left, y: top, width: right - left, height: bottom - top };
}

/**
 * Arranges the drawing automatically.
 *
 * @param model The model as read (its states and transitions).
 * @param layout The drawing being edited.
 * @param direction The way the diagram reads.
 * @returns The drawing with the states and notes placed, containers sized to their content and the routes returned to Automatic.
 */
export function arrangeStateMachine(model: StateMachineModel, layout: StateMachineLayout, direction: ArrangeDirection): StateMachineLayout {
  const states = new Map(model.states.map((s) => [s.id, s]));
  const known = new Set(layout.boxes.map((b) => b.id));
  const spans = new Map(layout.boxes.map((b) => [b.id, occupied(states.get(b.id), b)]));
  const frames = arrange(
    layout.boxes.map((b) => {
      const span = spans.get(b.id) as ArrangeFrame;
      const state = states.get(b.id);
      const ordinary = !state || !isMarkerKind(state.kind);
      return {
        id: b.id, width: span.width, height: span.height, parentId: b.parent_state_id,
        minWidth: ordinary ? STATE_DEFAULT_SIZE.width : undefined, minHeight: ordinary ? STATE_DEFAULT_SIZE.height : undefined,
      };
    }),
    model.transitions.filter((t) => known.has(t.source_state_id) && known.has(t.target_state_id))
      .map((t) => ({ source: t.source_state_id, target: t.target_state_id })),
    { direction, container: { padding: COMPOSITE_PADDING, header: COMPOSITE_HEADER_HEIGHT } },
  );
  const top = layout.boxes.filter((b) => !b.parent_state_id || !known.has(b.parent_state_id));
  const originX = top.length === 0 ? 0 : Math.min(...top.map((b) => (spans.get(b.id) as ArrangeFrame).x));
  const originY = top.length === 0 ? 0 : Math.min(...top.map((b) => (spans.get(b.id) as ArrangeFrame).y));
  const holders = new Set(layout.boxes.flatMap((b) => (b.parent_state_id ? [b.parent_state_id] : [])));
  const shifts = new Map<string, Shift>();
  const obstacles: ArrangeFrame[] = [];
  const boxes = layout.boxes.map((b) => {
    const f = frames.get(b.id);
    if (!f) return b;
    const span = spans.get(b.id) as ArrangeFrame;
    const x = Math.round(f.x + originX + (b.x - span.x));
    const y = Math.round(f.y + originY + (b.y - span.y));
    shifts.set(b.id, { dx: x - b.x, dy: y - b.y });
    // A frame holding states is no obstacle: a note may sit inside it.
    if (!holders.has(b.id)) obstacles.push({ x: x + (span.x - b.x), y: y + (span.y - b.y), width: span.width, height: span.height });
    return holders.has(b.id) ? { ...b, x, y, width: Math.round(f.width), height: Math.round(f.height) } : { ...b, x, y };
  });
  const transitionEnds = new Map(model.transitions.map((t) => [t.id, [t.source_state_id, t.target_state_id]]));
  const notes = arrangeNotes(
    layout.notes, shifts,
    (leader) => {
      const target = leaderOf(leader);
      if (target?.kind === "state") return [target.stateId];
      if (target?.kind === "transition") return transitionEnds.get(target.transitionId) ?? [];
      return [];
    },
    obstacles,
  );
  return {
    ...layout, boxes, notes,
    points: layout.points.map((p) => ({ ...p, source_point: null, target_point: null, points: [] })),
  };
}
