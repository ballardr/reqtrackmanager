/**
 * Module: modules/architecture/diagramPeek
 *
 * The pure rules of the peek panel, a read-only preview of what is inside a block: which diagrams a block offers, the trail
 * of previews a person has drilled through, and the address of the page a preview opens.
 *
 * Design decisions:
 * - A block offers its open block diagrams of its inside, then its state machine diagrams, as the model lists them; an element
 *   the person cannot read offers nothing, so a locked box never shows a preview control.
 * - A preview is a trail, not a stack of panels: drilling into a box of the previewed diagram adds a step and Back removes
 *   one. With several choices the first step is the list of them, so Back from the first preview returns to the list.
 */
import type { ModelElement } from "./types";
import { blockDiagramPath, stateMachinePath } from "./stateMachineLinks";

/** A diagram a preview can show: a block diagram of an element's inside, or a state machine diagram that describes it. */
export interface PeekTarget {
  kind: "diagram" | "machine";
  id: string;
  code: string;
  name: string;
}

/** What the panel shows: the element it was opened for, its choices and the trail of previews drilled through. */
export interface PeekState {
  /** The element the panel was opened from, named in the list heading. */
  title: string;
  /** What the element offers; the list is shown while the trail is empty. */
  choices: PeekTarget[];
  /** The diagrams previewed, the last one shown. */
  trail: PeekTarget[];
}

/**
 * @param element A block's element as the model lists it.
 * @returns What the block offers a preview of: its inner block diagrams, then its state machine diagrams; none when locked.
 */
export function peekChoicesOf(element: Pick<ModelElement, "locked" | "inner_diagrams" | "state_machines">): PeekTarget[] {
  if (element.locked) return [];
  return [
    ...element.inner_diagrams.map<PeekTarget>((d) => ({ kind: "diagram", id: d.id, code: d.unique_code, name: d.name })),
    ...element.state_machines.map<PeekTarget>((m) => ({ kind: "machine", id: m.id, code: m.unique_code, name: m.name })),
  ];
}

/**
 * @param title The element's name.
 * @param choices What the element offers.
 * @param chosen The diagram to show first; omitted, a single choice is shown at once and several are listed.
 * @returns The panel's first state.
 */
export function openPeek(title: string, choices: PeekTarget[], chosen?: PeekTarget): PeekState {
  const first = chosen ?? (choices.length === 1 ? choices[0] : undefined);
  return { title, choices, trail: first ? [first] : [] };
}

/** @returns The state with `target` previewed next (a step deeper). */
export function drillInto(state: PeekState, target: PeekTarget): PeekState {
  return { ...state, trail: [...state.trail, target] };
}

/** @returns Whether Back has somewhere to go: an earlier preview, or the list of choices. */
export function canGoBack(state: PeekState): boolean {
  return state.trail.length > 1 || (state.trail.length === 1 && state.choices.length > 1);
}

/** @returns The state one step back (the list of choices after the first preview). */
export function goBack(state: PeekState): PeekState {
  return { ...state, trail: state.trail.slice(0, -1) };
}

/** @returns The diagram being previewed, or undefined while the list of choices is shown. */
export function currentOf(state: PeekState): PeekTarget | undefined {
  return state.trail[state.trail.length - 1];
}

/**
 * @param state The panel's state.
 * @param label Names a diagram the way the person's code setting asks.
 * @returns The text of the Back control: the diagram it returns to, or the element whose choices it lists.
 */
export function backLabelOf(state: PeekState, label: (target: PeekTarget) => string): string {
  const previous = state.trail[state.trail.length - 2];
  return previous ? label(previous) : `Inside ${state.title}`;
}

/**
 * @param projectId The project.
 * @param target The previewed diagram.
 * @param fromDiagramId The block diagram the person is working on, which a state machine's return link goes back to.
 * @returns The address of the page that edits the diagram.
 */
export function peekPath(projectId: string, target: PeekTarget, fromDiagramId?: string): string {
  return target.kind === "machine" ? stateMachinePath(projectId, target.id, fromDiagramId) : blockDiagramPath(projectId, target.id);
}
