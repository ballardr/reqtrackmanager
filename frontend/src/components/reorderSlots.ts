/**
 * Module: components/reorderSlots
 *
 * The places a row of an ordered list or tree can be moved to, worked out from the visible rows alone, and how a pointer
 * position or an arrow key picks one.
 *
 * Responsibilities:
 * - `slotsFor`: every distinct place the moving row can land, as a gap between two visible rows plus a depth, with the
 *   parent it then has and its position among that parent's children.
 * - `slotAtPoint`: the slot at the gap nearest a pointer, and at that gap the depth whose indentation is nearest; a gap with
 *   no slot (the row's own place, a refused parent) offers none rather than a farther one.
 * - `slotAfterKey`: the slot an arrow key leads to from the current one (or from the row's own place).
 * - `menuMoves`: the one-step moves a menu offers (up, down, into the row above, out of the parent) as slots.
 * - `movableRows`: the rows that have at least one slot, so a row with nowhere to go draws no grip.
 * - `placeOf`: a move as the place, counted from 1, that a request names.
 * - `reorderRowsOf`: the rows of a `FolderTreeList`.
 * - `flatRows` and `moveItem`: the rows of a list with no levels, and that list with one item at its new place.
 *
 * Design decisions:
 * - Pure and order-based, like `treeGuides`: no DOM, no record types. The caller maps a slot back to its own move.
 * - A slot is a gap and a depth, not a row and a zone: a line drawn between two rows reads the same however it was chosen,
 *   and the gap below a row offers the depths from the next row's up to one deeper than the row above, so "after the row",
 *   "before the next row" and "as a child of the row" are one set of choices.
 * - A place the row already holds, a place inside the row's own subtree and a place `allowParent` refuses are not slots, so
 *   every slot is a real, legal move.
 * - `position` counts the new parent's children with the moving row removed, so it is what a move function takes.
 *
 * External dependencies: none.
 */
import type { FolderNode } from "../utils/reportFolders";

/** A visible row of the list, in display order. */
export interface ReorderRow {
  id: string;
  /** The row's parent, or `null` at the top level. */
  parentId: string | null;
  /** The row's depth (0 at the top level). */
  depth: number;
  /** All the row's children, shown or folded away. */
  childCount: number;
  /** Whether the row's children are shown (a row with none counts as shown). */
  expanded: boolean;
}

/** A place a row can land. */
export interface ReorderSlot {
  /** The line is drawn between row `gap - 1` and row `gap` (above the first row for 0, below the last for the row count). */
  gap: number;
  /** The depth the row has there; the line is indented to it. */
  depth: number;
  /** The row's new parent, or `null` at the top level. */
  parentId: string | null;
  /** The row's position among the new parent's children, with the moving row removed. */
  position: number;
}

/** Where the lines are on screen, in one coordinate space. */
export interface ReorderGeometry {
  /** The y of each gap, one more than there are rows. */
  boundaries: readonly number[];
  /** The x a line of that depth starts at. */
  xOf: (depth: number) => number;
}

/** The rules a list gives its moves, by mover (`RowReorder` takes the same ones). */
export interface MoveRules {
  nest?: boolean;
  /** Whether a row of a tree only changes place among the children of its own parent; it then never changes level. */
  siblingsOnly?: boolean;
  /** For siblings that stand in several runs, each with an order of its own (an organisation's rows, then the project's):
   * the run a row belongs to, or `null` for a row that cannot be moved. A row lands only within its run. */
  groupOf?: (id: string) => string | null;
  allowParent?: (moverId: string, parentId: string | null) => boolean;
  allowSlot?: (moverId: string, parentId: string | null, position: number) => boolean;
}

export interface SlotOptions {
  /** Whether a row may take children (default true); a flat list passes false. */
  nest?: boolean;
  /** Whether the row may become a child of `parentId` (`null` is the top level); a refusal removes those slots. */
  allowParent?: (parentId: string | null) => boolean;
  /** Whether the row may land at `position` under `parentId`; for a parent whose children are of kinds kept in separate runs. */
  allowSlot?: (parentId: string | null, position: number) => boolean;
}

const keyOf = (parentId: string | null): string => parentId ?? "";

/** The index of the row after the mover's last descendant. */
function subtreeEnd(rows: readonly ReorderRow[], index: number): number {
  let end = index + 1;
  while (end < rows.length && rows[end].depth > rows[index].depth) end += 1;
  return end;
}

/**
 * @param rows The visible rows in display order.
 * @param moverId The id of the row being moved (a row of `rows`).
 * @param options Nesting and parent rules.
 * @returns The distinct places the row can land, ordered by gap and then by depth; empty when `moverId` is not a row.
 */
export function slotsFor(rows: readonly ReorderRow[], moverId: string, options: SlotOptions = {}): ReorderSlot[] {
  const mi = rows.findIndex((r) => r.id === moverId);
  if (mi < 0) return [];
  const { nest = true, allowParent, allowSlot } = options;
  const mover = rows[mi];
  const me = subtreeEnd(rows, mi);
  const inside = new Set(rows.slice(mi, me).map((r) => r.id));

  const seen = new Map<string, number>();
  const positions = rows.map((r) => {
    const at = seen.get(keyOf(r.parentId)) ?? 0;
    seen.set(keyOf(r.parentId), at + 1);
    return at;
  });
  const byId = new Map(rows.map((r, i) => [r.id, { row: r, position: positions[i] }]));
  const moverPosition = positions[mi];

  const slots: ReorderSlot[] = [];
  for (let gap = 0; gap <= rows.length; gap += 1) {
    if (gap > mi && gap < me) continue;
    const prev = gap > 0 ? rows[gap - 1] : undefined;
    const next = gap < rows.length ? rows[gap] : undefined;
    const lowest = next ? next.depth : 0;
    const highest = prev ? prev.depth + (nest ? 1 : 0) : 0;
    for (let depth = lowest; depth <= highest; depth += 1) {
      let parentId: string | null;
      let index: number;
      if (prev && depth === prev.depth + 1) {
        parentId = prev.id;
        index = prev.expanded ? 0 : prev.childCount;
      } else if (prev) {
        let ancestor = prev;
        while (ancestor.depth > depth) {
          const up = ancestor.parentId === null ? undefined : byId.get(ancestor.parentId);
          if (!up) break;
          ancestor = up.row;
        }
        if (ancestor.depth !== depth) continue;
        parentId = ancestor.parentId;
        index = (byId.get(ancestor.id)?.position ?? 0) + 1;
      } else {
        parentId = null;
        index = 0;
      }
      if (parentId !== null && inside.has(parentId)) continue;
      if (allowParent && !allowParent(parentId)) continue;
      const same = parentId === mover.parentId;
      const position = same && index > moverPosition ? index - 1 : index;
      if (same && position === moverPosition) continue;
      if (allowSlot && !allowSlot(parentId, position)) continue;
      slots.push({ gap, depth, parentId, position });
    }
  }
  return slots;
}

/**
 * @param rows The visible rows in display order.
 * @param moverId The id of the row being moved.
 * @param rules The list's rules, as `RowReorder` takes them.
 * @returns The places that row can land under those rules.
 */
export function slotsOfRow(rows: readonly ReorderRow[], moverId: string, rules: MoveRules = {}): ReorderSlot[] {
  const { nest, siblingsOnly, groupOf, allowParent, allowSlot } = rules;
  const parent = rows.find((r) => r.id === moverId)?.parentId ?? null;
  const own = siblingsOnly || groupOf ? parent : undefined;
  const group = groupOf?.(moverId);
  if (group === null) return [];
  const run = groupOf ? rows.filter((r) => r.parentId === parent).map((r) => groupOf(r.id) === group) : undefined;
  return slotsFor(rows, moverId, {
    // The place above the first child of a parent is a place inside that parent, so siblings need the nested places too.
    nest: siblingsOnly || nest,
    allowParent: own !== undefined || allowParent
      ? (parentId) => (own === undefined || parentId === own) && (!allowParent || allowParent(moverId, parentId))
      : undefined,
    allowSlot: run || allowSlot
      ? (parentId, position) => (!run || run[position]) && (!allowSlot || allowSlot(moverId, parentId, position))
      : undefined,
  });
}

/**
 * @param rows The visible rows in display order.
 * @param move The row that moves and its position among its siblings (`RowMove`).
 * @param groupOf The runs of the list (`MoveRules.groupOf`); omit it for siblings in one order.
 * @returns The row's new place among its siblings, or among those of its own run, counted from 1.
 */
export function placeOf(
  rows: readonly ReorderRow[], move: { id: string; parentId: string | null; position: number }, groupOf?: (id: string) => string | null,
): number {
  if (!groupOf) return move.position + 1;
  const group = groupOf(move.id);
  return move.position - rows.filter((r) => r.parentId === move.parentId).findIndex((r) => groupOf(r.id) === group) + 1;
}

/**
 * @param slots The slots of the moving row.
 * @param geometry Where the lines are.
 * @param point The pointer, in the geometry's coordinates.
 * @param rows The visible rows, to leave out the rows of the moving row's own subtree.
 * @param moverId The moving row.
 * @returns The slot at the gap nearest the pointer, or `null` when that gap offers none or the pointer is over the moving row itself.
 */
export function slotAtPoint(
  slots: readonly ReorderSlot[], geometry: ReorderGeometry, point: { x: number; y: number },
  rows: readonly ReorderRow[], moverId: string,
): ReorderSlot | null {
  if (slots.length === 0) return null;
  const mi = rows.findIndex((r) => r.id === moverId);
  if (mi >= 0) {
    const me = subtreeEnd(rows, mi);
    if (point.y > geometry.boundaries[mi] && point.y < geometry.boundaries[me]) return null;
  }
  let nearest = 0;
  for (let gap = 1; gap < geometry.boundaries.length; gap += 1) {
    if (Math.abs(point.y - geometry.boundaries[gap]) < Math.abs(point.y - geometry.boundaries[nearest])) nearest = gap;
  }
  let best: ReorderSlot | null = null;
  let bestColumn = Infinity;
  for (const slot of slots) {
    if (slot.gap !== nearest) continue;
    const column = Math.abs(point.x - geometry.xOf(slot.depth));
    if (column < bestColumn) {
      best = slot;
      bestColumn = column;
    }
  }
  return best;
}

/** The slot at the point a slot's line starts at, so a keyboard move and a pointer move name the same place. */
export function slotPoint(slot: ReorderSlot, geometry: ReorderGeometry): { x: number; y: number } {
  return { x: geometry.xOf(slot.depth), y: geometry.boundaries[slot.gap] ?? 0 };
}

export type SlotKey = "up" | "down" | "left" | "right";

/**
 * @param slots The slots of the moving row.
 * @param current The slot the row is over, or `null` before the first key.
 * @param key The arrow pressed: up and down change the gap, left and right the depth at the same gap.
 * @param rows The visible rows.
 * @param moverId The moving row; with no `current` the keys start from its own place.
 * @returns The slot the key leads to, or `null` when there is none that way.
 */
export function slotAfterKey(
  slots: readonly ReorderSlot[], current: ReorderSlot | null, key: SlotKey, rows: readonly ReorderRow[], moverId: string,
): ReorderSlot | null {
  const mi = rows.findIndex((r) => r.id === moverId);
  if (mi < 0) return null;
  const mover = rows[mi];
  const me = subtreeEnd(rows, mi);
  const at = current ?? { gap: mi, depth: mover.depth, parentId: mover.parentId, position: -1 };
  const nearest = (candidates: ReorderSlot[]) => candidates.reduce<ReorderSlot | null>((best, slot) => {
    if (!best) return slot;
    const a = Math.abs(slot.depth - at.depth);
    const b = Math.abs(best.depth - at.depth);
    return a < b || (a === b && slot.depth < best.depth) ? slot : best;
  }, null);

  if (key === "left" || key === "right") {
    const gap = current === null ? (key === "left" ? me : mi) : current.gap;
    const same = slots.filter((s) => s.gap === gap && (key === "right" ? s.depth > at.depth : s.depth < at.depth));
    if (same.length === 0) return null;
    return same.reduce((best, slot) => (key === "right" ? (slot.depth < best.depth ? slot : best) : (slot.depth > best.depth ? slot : best)));
  }
  const past = current === null ? (key === "down" ? me : mi) : current.gap;
  const ahead = slots.filter((s) => (key === "down" ? s.gap > past : s.gap < past));
  if (ahead.length === 0) return null;
  const gap = key === "down" ? Math.min(...ahead.map((s) => s.gap)) : Math.max(...ahead.map((s) => s.gap));
  return nearest(ahead.filter((s) => s.gap === gap));
}

/** A one-step move a menu offers. */
export interface MenuMove {
  kind: "up" | "down" | "into" | "out";
  slot: ReorderSlot;
}

/**
 * @param slots The slots of the moving row.
 * @param rows The visible rows.
 * @param moverId The moving row.
 * @returns The one-step moves open to the row: up and down among its siblings, into the sibling above (its last child)
 *   and out of its parent (next to it).
 */
export function menuMoves(slots: readonly ReorderSlot[], rows: readonly ReorderRow[], moverId: string): MenuMove[] {
  const mover = rows.find((r) => r.id === moverId);
  if (!mover) return [];
  const siblings = rows.filter((r) => r.parentId === mover.parentId);
  const at = siblings.findIndex((r) => r.id === moverId);
  const moves: MenuMove[] = [];
  const find = (parentId: string | null, position: number) => slots.find((s) => s.parentId === parentId && s.position === position);
  const up = at > 0 ? find(mover.parentId, at - 1) : undefined;
  if (up) moves.push({ kind: "up", slot: up });
  const down = at < siblings.length - 1 ? find(mover.parentId, at + 1) : undefined;
  if (down) moves.push({ kind: "down", slot: down });
  const above = at > 0 ? siblings[at - 1] : undefined;
  const into = above ? find(above.id, above.childCount) : undefined;
  if (into) moves.push({ kind: "into", slot: into });
  const parent = mover.parentId === null ? undefined : rows.find((r) => r.id === mover.parentId);
  if (parent) {
    const peers = rows.filter((r) => r.parentId === parent.parentId);
    const out = find(parent.parentId, peers.findIndex((r) => r.id === parent.id) + 1);
    if (out) moves.push({ kind: "out", slot: out });
  }
  return moves;
}

/**
 * @param rows The visible rows in display order.
 * @param rules The list's nesting and landing rules, as `RowReorder` takes them.
 * @returns The ids of the rows that have at least one place to go, found with the function the drag uses (`slotsOfRow`) so
 *   a grip is drawn exactly where a move exists. A row that moves only among its siblings needs just another sibling.
 */
export function movableRows(rows: readonly ReorderRow[], rules: MoveRules = {}): Set<string> {
  const { nest, siblingsOnly, groupOf, allowParent, allowSlot } = rules;
  if (!allowParent && !allowSlot && (siblingsOnly || groupOf || (nest === false && rows.every((r) => r.depth === 0)))) {
    const groups = rows.map((r) => (groupOf ? groupOf(r.id) : ""));
    const peers = new Map<string, number>();
    const peersOf = (i: number) => JSON.stringify([rows[i].parentId, groups[i]]);
    rows.forEach((_, i) => peers.set(peersOf(i), (peers.get(peersOf(i)) ?? 0) + 1));
    return new Set(rows.filter((_, i) => groups[i] !== null && (peers.get(peersOf(i)) ?? 0) > 1).map((r) => r.id));
  }
  return new Set(rows.filter((row) => slotsOfRow(rows, row.id, rules).length > 0).map((row) => row.id));
}

/**
 * @param ids The ids of a list with no levels, in display order.
 * @returns Its rows for `RowReorder` (with `nest={false}`).
 */
export function flatRows(ids: readonly string[]): ReorderRow[] {
  return ids.map((id) => ({ id, parentId: null, depth: 0, childCount: 0, expanded: true }));
}

/**
 * @param items An ordered list.
 * @param from The index of the item that moves.
 * @param position Its index once it has moved (`RowMove.position`).
 * @returns The list in its new order; the given one is not changed.
 */
export function moveItem<T>(items: readonly T[], from: number, position: number): T[] {
  const next = [...items];
  const [moved] = next.splice(from, 1);
  next.splice(position, 0, moved);
  return next;
}

/**
 * @param nodes A tree listed in the given order (`order="given"` of `FolderTreeList`).
 * @param expanded The ids of the open folders.
 * @returns Its visible rows as `RowReorder` takes them.
 */
export function reorderRowsOf<T>(nodes: readonly FolderNode<T>[], expanded: ReadonlySet<string>, depth = 0, parentId: string | null = null): ReorderRow[] {
  return nodes.flatMap((node) => {
    const open = node.kind !== "folder" || expanded.has(node.id);
    const row = { id: node.id, parentId, depth, childCount: node.children.length, expanded: open };
    return open ? [row, ...reorderRowsOf(node.children, expanded, depth + 1, node.id)] : [row];
  });
}
