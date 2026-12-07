/**
 * Module: modules/architecture/diagramArrangeNotes
 *
 * The parts of an automatic arrangement that concern notes and line routes, shared by the block diagram and the state machine
 * diagram (their layouts hold the same `EditorNote`s):
 * - `arrangeNotes`: a note follows the boxes its leaders point at (it keeps its place relative to them) and is moved clear of
 *   anything it would cover; its leaders return to Automatic, because their vertices belonged to the earlier arrangement.
 * - `leaderRoutesSet`: how many leaders have a chosen start point or vertices, so a caller can ask before discarding them.
 * Pure functions with no React.
 */
import { noteFrame, type EditorLeader, type EditorNote } from "./noteModel";
import type { ArrangeFrame } from "./diagramArrange";

/** Space kept between a note and what it was moved clear of. */
const NOTE_GAP = 16;
/** The most steps a note is moved clear in; a note that still overlaps then is left where it is. */
const MAX_CLEAR_STEPS = 200;

/** How far a box moved. */
export interface Shift {
  dx: number;
  dy: number;
}

const overlaps = (a: ArrangeFrame, b: ArrangeFrame): boolean =>
  a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;

/** @param leader A leader. @returns True when it has a chosen start point or vertices. */
export const leaderRouteIsSet = (leader: Pick<EditorLeader, "start_point" | "points">): boolean => leader.start_point !== null || leader.points.length > 0;

/** @param notes The notes of a layout. @returns How many of their leaders have a route a person chose. */
export function leaderRoutesSet(notes: readonly EditorNote[]): number {
  return notes.reduce((sum, n) => sum + n.leaders.filter(leaderRouteIsSet).length, 0);
}

/**
 * Moves each note with the boxes it points at, then clear of the boxes and notes already placed.
 *
 * @param notes The notes of the layout.
 * @param shifts How far each box that moved went, by the box's id.
 * @param endsOf The ids of the boxes a leader points at (a line's two ends for a leader that points at a line); none for a free point.
 * @param obstacles The frames the notes must not cover: the boxes as arranged.
 * @returns The notes, moved, with every leader's start point and vertices cleared. A note pointing at no box that moved keeps its place
 *   unless it now covers something.
 */
export function arrangeNotes(
  notes: readonly EditorNote[], shifts: ReadonlyMap<string, Shift>, endsOf: (leader: EditorLeader) => readonly string[], obstacles: readonly ArrangeFrame[],
): EditorNote[] {
  const placed: ArrangeFrame[] = [...obstacles];
  return notes.map((note) => {
    const moved = note.leaders.flatMap((l) => endsOf(l)).flatMap((id) => { const s = shifts.get(id); return s ? [s] : []; });
    const dx = moved.length === 0 ? 0 : moved.reduce((sum, s) => sum + s.dx, 0) / moved.length;
    const dy = moved.length === 0 ? 0 : moved.reduce((sum, s) => sum + s.dy, 0) / moved.length;
    const size = noteFrame(note);
    const x = Math.round(note.x + dx);
    let y = Math.round(note.y + dy);
    for (let step = 0; step < MAX_CLEAR_STEPS; step += 1) {
      const frame = { x, y, ...size };
      const hit = placed.find((p) => overlaps(frame, p));
      if (!hit) break;
      y = Math.round(hit.y + hit.height + NOTE_GAP);
    }
    placed.push({ x, y, ...size });
    return { ...note, x, y, leaders: note.leaders.map((l) => ({ ...l, start_point: null, points: [] })) };
  });
}
