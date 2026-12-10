/**
 * Module: modules/workflow_capture/drawingPlaces
 *
 * The places a person gave the shapes of the BPMN view that no record holds: the automatic start and end event of a
 * process and the error boundary event of a failure connection.
 *
 * Responsibilities: name each place (`autoKey`, `boundaryKey`), change a content's places (`setPlace`, `clearLevel`) and
 * carry them to the ids the server gave new records (`storedPlaces`, `samePlaces`).
 *
 * Design decisions:
 * - One dictionary on the content, `{key: place}`, as the server keeps it (`backend/.../drawing_places.py`, which holds
 *   the same key shapes). A key is built from the ids of the records it depends on, so it follows them when they are copied
 *   and is dropped when they go.
 * - An automatic event's place is `{x, y}` in the coordinates of a saved step position; a boundary event's is `{side,
 *   offset}`: its activity's edge and its centre's distance along it.
 *
 * Dependencies: `types`.
 */
import type { BoundarySide } from "./bpmnRouting";
import type { Step, WorkflowContent } from "./types";

/** What an automatic event's id begins with, ahead of `start` or `end`. */
export const AUTO_PREFIX = "auto-";

/** Where a person put an automatic event: a saved position. */
export interface AutoPlace {
  x: number;
  y: number;
}

/** Where a person put an error boundary event: its activity's edge and its centre's distance along that edge. */
export interface BoundaryPlace {
  side: BoundarySide;
  offset: number;
}

export type DrawingPlace = AutoPlace | BoundaryPlace;

/** The key, and the canvas id, of the automatic `start` or `end` event of a process (the steps of one parent in one pool). */
export const autoKey = (kind: "start" | "end", scope: string | null, pool: string | null): string =>
  `${AUTO_PREFIX}${kind}-${scope ?? "top"}-${pool ?? "none"}`;

/** The key of the error boundary event of the failure connection from one step to another. */
export const boundaryKey = (sourceStepId: string, targetStepId: string): string => `boundary:${sourceStepId}:${targetStepId}`;

/** The content with one place set, or removed when `place` is `null`. */
export function setPlace(content: WorkflowContent, key: string, place: DrawingPlace | null): WorkflowContent {
  const rest = Object.fromEntries(Object.entries(content.drawing_places).filter(([existing]) => existing !== key));
  return { ...content, drawing_places: place ? { ...rest, [key]: place } : rest };
}

/** Whether a place key belongs to the level of the outline drawn (the steps of `level`, or the top level). */
function atLevel(key: string, level: string | null, steps: readonly Step[]): boolean {
  if (key.startsWith(AUTO_PREFIX)) return key.split("-").slice(2).join("-").startsWith(`${level ?? "top"}-`);
  const source = key.split(":")[1];
  return steps.find((s) => s.id === source)?.parent_step_id === level;
}

/** The content with every place of one level's automatic and boundary events removed. */
export function clearLevel(content: WorkflowContent, level: string | null): WorkflowContent {
  const kept = Object.entries(content.drawing_places).filter(([key]) => !atLevel(key, level, content.steps));
  return { ...content, drawing_places: Object.fromEntries(kept) };
}

/** Whether a level has a place to clear. */
export const hasPlaces = (content: WorkflowContent, level: string | null): boolean =>
  Object.keys(content.drawing_places).some((key) => atLevel(key, level, content.steps));

/**
 * The places as the server stores them: each key's ids replaced by the ids the server gave new records, and the places of
 * records that are not in the content left out.
 *
 * @param created `{the browser's id: the server's id}` of the records made in this editing session.
 */
export function storedPlaces(content: WorkflowContent, created: ReadonlyMap<string, string>): Record<string, DrawingPlace> {
  const known = new Set([...content.steps.map((s) => s.id), ...content.lanes.map((l) => l.id)].map((id) => created.get(id) ?? id));
  const found: Record<string, DrawingPlace> = {};
  for (const [key, place] of Object.entries(content.drawing_places)) {
    let renamed = key;
    for (const [made, stored] of created) renamed = renamed.split(made).join(stored);
    const ids = renamed.match(/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/g) ?? [];
    if (ids.every((id) => known.has(id)) && !renamed.includes("new:")) found[renamed] = place;
  }
  return found;
}

/** Whether two sets of places are equal, whatever the order of their keys. */
export function samePlaces(a: Record<string, DrawingPlace>, b: Record<string, DrawingPlace>): boolean {
  const left = Object.keys(a).sort();
  const right = Object.keys(b).sort();
  return left.length === right.length && left.every((key, i) => key === right[i] && JSON.stringify(sortedFields(a[key])) === JSON.stringify(sortedFields(b[key])));
}

const sortedFields = (place: DrawingPlace): [string, unknown][] => Object.entries(place).sort(([x], [y]) => x.localeCompare(y));
