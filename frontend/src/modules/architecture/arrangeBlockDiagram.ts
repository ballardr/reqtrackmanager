/**
 * Module: modules/architecture/arrangeBlockDiagram
 *
 * Automatic placement of a block diagram's layout (`diagramArrange` does the placing; this maps the layout to it and back).
 * - The boxes a view switch leaves visible are arranged by the lines drawn between them, at the size they are drawn at. A box a
 *   switch hides keeps its place. The arrangement keeps the top left corner the visible boxes had.
 * - Boundary boxes stay on the diagram's edge: an input, a two-way and a direction-not-shown box on the edge the flow starts
 *   from, an output on the edge it ends at, each level with the box inside that its connection ends at.
 * - Notes follow the boxes they point at; every line's attach points and vertices (and every note leader's) return to Automatic.
 *   A line's own shape and a connection's own route (which makes it a line apart) are kept.
 * Pure functions with no React.
 */
import { arrange, type ArrangeDirection, type ArrangeFrame } from "./diagramArrange";
import { arrangeNotes, leaderRoutesSet, type Shift } from "./diagramArrangeNotes";
import { boxFrame, type EditorBoundary, type EditorLayout } from "./diagramEditorModel";
import { leaderOf } from "./noteModel";
import type { DiagramAnchor, DiagramViewEdge } from "./types";

/** Space between the arranged boxes and a boundary box beside them, and between two boundary boxes on one edge. */
const BOUNDARY_GAP = 48;

/** The part of a resolved line the arrangement reads. */
type ArrangeLine = Pick<DiagramViewEdge, "id" | "source_element_id" | "target_element_id" | "source_is_boundary" | "target_is_boundary" | "connections">;

/** @param anchor A line's stored route. @returns True when it has an attach point or vertices a person chose. */
const anchorIsSet = (anchor: DiagramAnchor): boolean => anchor.source_point !== null || anchor.target_point !== null || anchor.points.length > 0;

/**
 * @param layout The layout.
 * @returns How many line routes and note leaders have a chosen attach point or vertices, which an arrangement discards.
 */
export function blockRoutesSet(layout: EditorLayout): number {
  return layout.anchors.filter(anchorIsSet).length + leaderRoutesSet(layout.notes);
}

/** The anchors with every attach point and vertex returned to Automatic; a pair route left holding only that is dropped. */
function clearedAnchors(anchors: readonly DiagramAnchor[]): DiagramAnchor[] {
  return anchors.flatMap((a) => {
    if (!a.connection_id && a.line_shape === null) return [];
    return [{ ...a, source_point: null, target_point: null, points: [] }];
  });
}

/** Places each boundary box beside the arranged boxes on its edge, level with the box its connection ends at. */
function placedBoundaries(
  boundaries: readonly EditorBoundary[], frames: ReadonlyMap<string, ArrangeFrame>, bounds: ArrangeFrame, direction: ArrangeDirection,
): EditorBoundary[] {
  const along = direction === "LR" ? "y" : "x";
  const across = direction === "LR" ? "x" : "y";
  const size = (b: EditorBoundary, axis: "x" | "y") => (axis === "x" ? b.width : b.height);
  const centreOf = (b: EditorBoundary): number => {
    const end = frames.get(b.scope_end_element_id);
    if (!end) return bounds[along] + size(b, along) / 2;
    return end[along] + (along === "x" ? end.width : end.height) / 2;
  };
  const trailing = (b: EditorBoundary) => b.shape === "output";
  const placed = new Map<string, EditorBoundary>();
  for (const edge of [false, true]) {
    const group = boundaries.filter((b) => trailing(b) === edge)
      .map((b) => ({ b, wanted: centreOf(b) - size(b, along) / 2 }))
      .sort((a, b) => a.wanted - b.wanted || a.b.connectionId.localeCompare(b.b.connectionId));
    let next = -Infinity;
    for (const { b, wanted } of group) {
      const at = Math.max(wanted, next);
      next = at + size(b, along) + BOUNDARY_GAP;
      const outside = edge
        ? bounds[across] + (across === "x" ? bounds.width : bounds.height) + BOUNDARY_GAP
        : bounds[across] - BOUNDARY_GAP - size(b, across);
      placed.set(b.connectionId, { ...b, [along]: Math.round(at), [across]: Math.round(outside) });
    }
  }
  return boundaries.map((b) => placed.get(b.connectionId) ?? b);
}

/**
 * Arranges the layout automatically.
 *
 * @param layout The layout being edited.
 * @param lines The resolved lines of the diagram.
 * @param hidden The elements a view switch hides (they keep their place and take no part).
 * @param direction The way the diagram reads.
 * @returns The layout with the boxes, boundary boxes and notes placed and the routes returned to Automatic.
 */
export function arrangeBlockDiagram(
  layout: EditorLayout, lines: readonly ArrangeLine[], hidden: ReadonlySet<string>, direction: ArrangeDirection,
): EditorLayout {
  const visible = layout.boxes.filter((b) => !hidden.has(b.elementId));
  const sizes = new Map(visible.map((b) => [b.elementId, boxFrame(b)]));
  const frames = arrange(
    visible.map((b) => ({ id: b.elementId, ...(sizes.get(b.elementId) as { width: number; height: number }) })),
    lines.filter((l) => !l.source_is_boundary && !l.target_is_boundary).map((l) => ({ source: l.source_element_id, target: l.target_element_id })),
    { direction },
  );
  const originX = visible.length === 0 ? 0 : Math.min(...visible.map((b) => b.x));
  const originY = visible.length === 0 ? 0 : Math.min(...visible.map((b) => b.y));
  const arranged = new Map<string, ArrangeFrame>();
  const shifts = new Map<string, Shift>();
  for (const b of visible) {
    const f = frames.get(b.elementId) as ArrangeFrame;
    const frame = { ...f, x: Math.round(f.x + originX), y: Math.round(f.y + originY) };
    arranged.set(b.elementId, frame);
    shifts.set(b.elementId, { dx: frame.x - b.x, dy: frame.y - b.y });
  }
  const boxes = layout.boxes.map((b) => {
    const frame = arranged.get(b.elementId);
    return frame ? { ...b, x: frame.x, y: frame.y } : b;
  });
  const all = [...arranged.values()];
  const bounds: ArrangeFrame = all.length === 0 ? { x: originX, y: originY, width: 0, height: 0 } : {
    x: Math.min(...all.map((f) => f.x)), y: Math.min(...all.map((f) => f.y)),
    width: Math.max(...all.map((f) => f.x + f.width)) - Math.min(...all.map((f) => f.x)),
    height: Math.max(...all.map((f) => f.y + f.height)) - Math.min(...all.map((f) => f.y)),
  };
  const boundaries = placedBoundaries(layout.boundaries, arranged, bounds, direction);
  const lineEnds = (connectionId: string): string[] => {
    const line = lines.find((l) => l.connections.some((c) => c.id === connectionId));
    return line ? [line.source_element_id, line.target_element_id] : [];
  };
  const notes = arrangeNotes(
    layout.notes, shifts,
    (leader) => {
      const target = leaderOf(leader);
      if (target?.kind === "element") return [target.elementId];
      if (target?.kind === "connection") return lineEnds(target.connectionId);
      return [];
    },
    [...all, ...boundaries],
  );
  return { ...layout, boxes, boundaries, notes, anchors: clearedAnchors(layout.anchors) };
}
