/**
 * Module: components/RowReorder
 *
 * The one control for changing the order of the rows of a list or tree: a grip on each row that is dragged with a mouse,
 * a pen or a touch (held for a moment), lifted with the keyboard, or clicked for a menu of one-step moves. The steps
 * outline of a workflow and the pools, lanes, areas and stages beside it use it; a list does not draw its own Move up and
 * Move down rows.
 *
 * Responsibilities:
 * - `RowReorder` wraps the list: it owns the drag (through `@dnd-kit/core`'s sensors, auto-scroll and drag overlay), the
 *   insertion line, the announcements for a screen reader and the move that a drop makes.
 * - `ReorderGrip` is the control in a row: draggable, lifted with Space, a menu on a click or Enter, unavailable (with its
 *   reason in a tooltip) while the list is not in the order that moving means. A row with no place to go draws no grip,
 *   so it offers neither the drag, the keyboard lift nor the menu.
 * - `movableRows` (in `reorderSlots`) names the rows that draw a grip, so a list leaves out the grip column when none does.
 * - The places a row can land come from `reorderSlots`; the caller says what a move does (`onMove`).
 *
 * Design decisions:
 * - One line shows where the row will land: between two rows, indented to the depth the row takes there. A pointer chooses
 *   the nearest gap and, among the depths that gap offers, the nearest indentation; the keyboard moves the line with Up
 *   and Down and changes the depth with Left and Right, then drops with Space and cancels with Escape.
 * - A pointer user who cannot drag has the same one-step moves in the grip's menu (WCAG 2.5.7), so no move needs a drag.
 * - Only `onMove` changes data: a drop outside every slot, or on the moving row, changes nothing.
 * - The geometry is measured from the rendered rows each time the pointer moves, so a row that is taller than its
 *   neighbours, a page that scrolls while dragging and a panel opened under a row need no special case.
 * - The rows are found through the grips, which register their row (`tr` or `[data-reorder-row]`), so the control wraps any
 *   table or list without the caller passing refs. A row that only groups the cells of a grid (`display: contents`) has no
 *   box of its own, so its place is the box around its cells.
 *
 * External dependencies: `@dnd-kit/core`, `Popover`, `ActionMenuList`, `Tooltip`, `reorderSlots`.
 */
import {
  DndContext, DragOverlay, KeyboardSensor, MouseSensor, TouchSensor, useDraggable, useSensor, useSensors,
  type Announcements, type DragEndEvent, type DragMoveEvent, type DragStartEvent, type KeyboardCoordinateGetter,
} from "@dnd-kit/core";
import { GripVertical } from "lucide-react";
import {
  createContext, useContext, useEffect, useLayoutEffect, useRef, useState, type MutableRefObject, type ReactNode,
} from "react";

import { useLatest } from "../hooks/useLatest";
import { ActionMenuList, type ActionMenuItem } from "./ActionMenu";
import { CellText } from "./CellText";
import { Popover } from "./Popover";
import { Tooltip } from "./Tooltip";
import {
  menuMoves, movableRows, slotAfterKey, slotAtPoint, slotPoint, slotsOfRow, type MenuMove, type ReorderGeometry, type ReorderRow, type ReorderSlot,
  type SlotKey,
} from "./reorderSlots";

export type { MoveRules, ReorderRow } from "./reorderSlots";

/** A move the viewer made: the row, its new parent (`null` at the top level) and its position among that parent's
 * children with the row removed. */
export interface RowMove {
  id: string;
  parentId: string | null;
  position: number;
}

/** How long a touch rests on a grip before the drag starts, so a swipe scrolls the page and a press lifts the row. */
const TOUCH_HOLD_MS = 250;
/** How far a mouse moves before a press on a grip is a drag and not a click. */
const MOUSE_DISTANCE_PX = 4;
/** Pixels of one level of indentation when no row shows one. */
const FALLBACK_INDENT_PX = 16;

const ARROW: Readonly<Record<string, SlotKey>> = { ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right" };

const QUIET: Announcements = {
  onDragStart: () => undefined, onDragMove: () => undefined, onDragOver: () => undefined,
  onDragEnd: () => undefined, onDragCancel: () => undefined,
};

interface LineBox {
  top: number;
  left: number;
}

interface Registered {
  row: HTMLElement;
}

interface ReorderContextValue {
  enabled: boolean;
  /** Whether the grips offer the menu alone. */
  menuOnly: boolean;
  /** The rows that have a place to go; any other row draws no grip. */
  movable: ReadonlySet<string>;
  disabledReason: string;
  labelOf: (id: string) => string;
  activeId: string | null;
  /** When the last drag ended, so the click that ends a mouse drag opens no menu. */
  endedAt: MutableRefObject<number>;
  register: (id: string, element: HTMLElement | null) => void;
  menuFor: (id: string) => ActionMenuItem[];
}

const ReorderContext = createContext<ReorderContextValue | null>(null);

/** The pointer's place in a mouse, touch or pen event, or `null` for a key. */
function pointOf(event: Event): { x: number; y: number } | null {
  if ("touches" in event && (event as TouchEvent).touches.length > 0) {
    const touch = (event as TouchEvent).touches[0];
    return { x: touch.clientX, y: touch.clientY };
  }
  if ("clientX" in event) return { x: (event as MouseEvent).clientX, y: (event as MouseEvent).clientY };
  return null;
}

/** The box of a row, or the box around its cells when the row itself has none (`display: contents`). */
function rowBox(row: HTMLElement): DOMRect {
  if (getComputedStyle(row).display !== "contents") return row.getBoundingClientRect();
  const boxes = [...row.children].map((cell) => cell.getBoundingClientRect()).filter((box) => box.width > 0 && box.height > 0);
  if (boxes.length === 0) return row.getBoundingClientRect();
  const left = Math.min(...boxes.map((box) => box.left));
  const top = Math.min(...boxes.map((box) => box.top));
  return new DOMRect(left, top, Math.max(...boxes.map((box) => box.right)) - left, Math.max(...boxes.map((box) => box.bottom)) - top);
}

/** The words that place a slot, for the announcements: "after Review the pictures", "first in Register". */
function describeSlot(slot: ReorderSlot, rows: readonly ReorderRow[], moverId: string, labelOf: (id: string) => string): string {
  const siblings = rows.filter((r) => r.parentId === slot.parentId && r.id !== moverId);
  const parent = slot.parentId === null ? "" : ` in ${labelOf(slot.parentId)}`;
  if (slot.position <= 0) return `first${parent}`;
  const before = siblings[slot.position - 1];
  if (!before || slot.position >= siblings.length + 1) return `last${parent}`;
  return `after ${labelOf(before.id)}${parent}`;
}

/**
 * Wraps a list whose rows carry a `ReorderGrip`. A row with no place to go (the only row of a list, a lane alone in the
 * only pool) draws no grip at all, whether or not the list can be moved now.
 *
 * @param rows The visible rows in display order, with their depth and parent (`reorderSlots`).
 * @param enabled Whether the rows can be moved now; false draws every grip unavailable.
 * @param disabledReason Why the rows cannot be moved now, shown in the grips' tooltip.
 * @param nest Whether a row may become a child of another (default true); a flat list passes false.
 * @param siblingsOnly Whether a row of a tree only changes place among the children of its own parent (default false).
 * @param groupOf For siblings that stand in several runs, each with an order of its own: the run of a row, or `null` for a row
 *   that cannot be moved. A row lands only within its run (`placeOf` counts its place there).
 * @param menuOnly Whether the grip only opens the menu of one-step moves, for rows laid out in more than one column (tiles),
 *   where a line between two rows has no meaning.
 * @param allowParent Whether `moverId` may become a child of `parentId` (`null` is the top level); a refusal removes those places.
 * @param allowSlot Whether `moverId` may land at `position` under `parentId`; a refusal removes that place.
 * @param noun What a row is called in the announcements and the menu ("step").
 * @param labelOf A row's name for the screen reader and the drag chip.
 * @param onMove Called with the move a drop or a menu row makes.
 * @param children The list, with a `ReorderGrip` in each row.
 */
export function RowReorder({
  rows, enabled, disabledReason = "", nest = true, siblingsOnly = false, groupOf, menuOnly = false, allowParent, allowSlot, noun, labelOf, onMove, children,
}: {
  rows: readonly ReorderRow[];
  enabled: boolean;
  disabledReason?: string;
  nest?: boolean;
  siblingsOnly?: boolean;
  groupOf?: (id: string) => string | null;
  menuOnly?: boolean;
  allowParent?: (moverId: string, parentId: string | null) => boolean;
  allowSlot?: (moverId: string, parentId: string | null, position: number) => boolean;
  noun: string;
  labelOf: (id: string) => string;
  onMove: (move: RowMove) => void;
  children: ReactNode;
}) {
  const wrapper = useRef<HTMLDivElement>(null);
  const elements = useRef(new Map<string, Registered>());
  const pointer = useRef<{ x: number; y: number } | null>(null);
  const endedAt = useRef(0);
  const live = useLatest({ rows, nest, siblingsOnly, groupOf, allowParent, allowSlot, labelOf, noun, onMove });
  const [activeId, setActiveId] = useState<string | null>(null);
  const activeRef = useLatest(activeId);
  const targetRef = useRef<ReorderSlot | null>(null);
  const slotsRef = useRef<ReorderSlot[]>([]);
  const [line, setLine] = useState<LineBox | null>(null);
  const [announcement, setAnnouncement] = useState("");
  /** The words for the row just picked up, spoken once its arrow keys are heard. */
  const pickedUp = useRef("");

  const slotsOf = (id: string): ReorderSlot[] => {
    const { rows: current, nest: canNest, siblingsOnly: siblings, groupOf: runOf, allowParent: allow, allowSlot: allowAt } = live.current;
    return slotsOfRow(current, id, { nest: canNest, siblingsOnly: siblings, groupOf: runOf, allowParent: allow, allowSlot: allowAt });
  };

  const register = (id: string, element: HTMLElement | null) => {
    if (element) elements.current.set(id, { row: element });
    else elements.current.delete(id);
  };

  /** The lines' places on screen, read from the rendered rows. */
  const measure = (): { geometry: ReorderGeometry; box: DOMRect } | null => {
    const host = wrapper.current;
    const current = live.current.rows;
    if (!host || current.length === 0) return null;
    const boxes = current.map((r) => {
      const row = elements.current.get(r.id)?.row;
      return row ? rowBox(row) : undefined;
    });
    if (boxes.some((b) => !b)) return null;
    const rects = boxes as DOMRect[];
    const boundaries = [rects[0].top, ...rects.slice(1).map((rect, i) => (rects[i].bottom + rect.top) / 2), rects[rects.length - 1].bottom];
    const level = host.querySelector<HTMLElement>(".tree-row__level");
    const indent = level?.getBoundingClientRect().width || FALLBACK_INDENT_PX;
    const index = current.findIndex((r) => elements.current.get(r.id)?.row.querySelector(".tree-row__body"));
    const body = index >= 0 ? elements.current.get(current[index].id)?.row.querySelector(".tree-row__body")?.getBoundingClientRect() : undefined;
    const left = body ? body.left - current[index].depth * indent : rects[0].left;
    return { geometry: { boundaries, xOf: (depth) => left + depth * indent }, box: host.getBoundingClientRect() };
  };

  /** Makes `slot` the place the row would land, and draws the line there. */
  const choose = (slot: ReorderSlot | null, measured: { geometry: ReorderGeometry; box: DOMRect } | null) => {
    targetRef.current = slot;
    if (!slot || !measured) return setLine(null);
    const at = slotPoint(slot, measured.geometry);
    setLine({ top: at.y - measured.box.top, left: at.x - measured.box.left });
  };

  useEffect(() => {
    if (!activeId) return undefined;
    const track = (event: PointerEvent) => { pointer.current = { x: event.clientX, y: event.clientY }; };
    window.addEventListener("pointermove", track, true);
    return () => window.removeEventListener("pointermove", track, true);
  }, [activeId]);

  useEffect(() => {
    if (!activeId) return undefined;
    const index = rows.findIndex((r) => r.id === activeId);
    if (index < 0) return undefined;
    let end = index + 1;
    while (end < rows.length && rows[end].depth > rows[index].depth) end += 1;
    const moving = rows.slice(index, end).map((r) => elements.current.get(r.id)?.row).filter((e): e is HTMLElement => !!e);
    moving.forEach((e) => e.classList.add("row-reorder__moving"));
    return () => moving.forEach((e) => e.classList.remove("row-reorder__moving"));
  }, [activeId, rows]);

  // Escape ends a lift and nothing else: a dialog around the list listens on the window and would close with it.
  useEffect(() => {
    if (!activeId) return undefined;
    const keep = (event: KeyboardEvent) => { if (event.key === "Escape") event.stopPropagation(); };
    document.addEventListener("keydown", keep);
    return () => document.removeEventListener("keydown", keep);
  }, [activeId]);

  // The drag library starts listening for arrow keys in a timer it sets as the row is picked up. This one is set after it,
  // so the row is announced as movable only when a key press moves it.
  useEffect(() => {
    if (!activeId) return undefined;
    const timer = setTimeout(() => setAnnouncement(pickedUp.current));
    return () => clearTimeout(timer);
  }, [activeId]);

  const coordinateGetter: KeyboardCoordinateGetter = (event, { currentCoordinates }) => {
    const key = ARROW[event.code];
    const id = activeRef.current;
    if (!key || !id) return undefined;
    const { rows: current, labelOf: name } = live.current;
    const next = slotAfterKey(slotsRef.current, targetRef.current, key, current, id);
    const measured = measure();
    if (!next || !measured) {
      setAnnouncement(`${name(id)} cannot go any further that way.`);
      return currentCoordinates;
    }
    choose(next, measured);
    setAnnouncement(`${name(id)} would go ${describeSlot(next, current, id, name)}.`);
    return slotPoint(next, measured.geometry);
  };
  const sensors = useSensors(
    useSensor(MouseSensor, { activationConstraint: { distance: MOUSE_DISTANCE_PX } }),
    useSensor(TouchSensor, { activationConstraint: { delay: TOUCH_HOLD_MS, tolerance: 8 } }),
    useSensor(KeyboardSensor, { keyboardCodes: { start: ["Space"], cancel: ["Escape"], end: ["Space"] }, coordinateGetter }),
  );

  function onDragStart(event: DragStartEvent) {
    const id = String(event.active.id);
    const keyboard = event.activatorEvent instanceof KeyboardEvent;
    pointer.current = keyboard ? null : pointOf(event.activatorEvent);
    slotsRef.current = slotsOf(id);
    choose(null, null);
    setActiveId(id);
    const { nest: canNest, siblingsOnly: siblings, labelOf: name } = live.current;
    pickedUp.current = `Picked up ${name(id)}. ${keyboard
      ? `Use Up and Down to choose where it goes${canNest && !siblings ? ", Right and Left to change its parent" : ""}. Space drops it and Escape cancels.`
      : "Drag to the place it should go."}`;
  }

  function onDragMove(event: DragMoveEvent) {
    const id = String(event.active.id);
    if (event.activatorEvent instanceof KeyboardEvent || !pointer.current) return;
    const measured = measure();
    if (!measured) return;
    const { rows: current, labelOf: name } = live.current;
    const next = slotAtPoint(slotsRef.current, measured.geometry, pointer.current, current, id);
    const was = targetRef.current;
    if (next?.gap === was?.gap && next?.depth === was?.depth && next?.parentId === was?.parentId && next?.position === was?.position) return;
    choose(next, measured);
    if (next) setAnnouncement(`${name(id)} would go ${describeSlot(next, current, id, name)}.`);
  }

  function finish(message: string) {
    endedAt.current = Date.now();
    setActiveId(null);
    choose(null, null);
    pointer.current = null;
    setAnnouncement(message);
  }

  function onDragEnd(event: DragEndEvent) {
    const id = String(event.active.id);
    const slot = targetRef.current;
    const { rows: current, labelOf: name, onMove: move } = live.current;
    if (!slot) return finish(`${name(id)} was not moved.`);
    const words = describeSlot(slot, current, id, name);
    finish(`Dropped ${name(id)} ${words}.`);
    move({ id, parentId: slot.parentId, position: slot.position });
  }

  const menuFor = (id: string): ActionMenuItem[] => {
    const { rows: current, noun: what, onMove: move } = live.current;
    const labels: Record<MenuMove["kind"], string> = {
      up: "Move up", down: "Move down", into: `Make a child of the ${what} above`, out: "Move out of its parent",
    };
    const moves = menuMoves(slotsOf(id), current, id);
    if (moves.length === 0) return [{ label: `No other place to move this ${what}`, disabled: true, onSelect: () => undefined }];
    return moves.map((m) => ({ label: labels[m.kind], key: m.kind, onSelect: () => move({ id, parentId: m.slot.parentId, position: m.slot.position }) }));
  };

  const movable = movableRows(rows, { nest, siblingsOnly, groupOf, allowParent, allowSlot });
  const context: ReorderContextValue = { enabled, menuOnly, movable, disabledReason, labelOf, activeId, endedAt, register, menuFor };

  return (
    <ReorderContext.Provider value={context}>
      <DndContext
        sensors={sensors}
        collisionDetection={() => []}
        accessibility={{
          announcements: QUIET,
          screenReaderInstructions: {
            draggable: `Press Space to lift this ${noun}, the arrow keys to choose where it goes, Space to drop it and Escape to cancel. Press Enter for a menu of moves.`,
          },
        }}
        onDragStart={onDragStart}
        onDragMove={onDragMove}
        onDragEnd={onDragEnd}
        onDragCancel={() => finish(`Move cancelled. ${activeId ? labelOf(activeId) : `The ${noun}`} is where it was.`)}
      >
        <div ref={wrapper} className="row-reorder" data-reordering={activeId ? "true" : undefined}>
          {children}
          {activeId && line && (
            <span className="row-reorder__line" aria-hidden="true" style={{ top: line.top, left: line.left }} />
          )}
        </div>
        <DragOverlay dropAnimation={null}>
          {activeId ? <span className="row-reorder__chip"><CellText lines={1}>{labelOf(activeId)}</CellText></span> : null}
        </DragOverlay>
      </DndContext>
      <div className="sr-only" role="status" aria-live="assertive" data-reorder-live="">{announcement}</div>
    </ReorderContext.Provider>
  );
}

/**
 * The control in a row that moves it. Place it in the row's first cell (inside a table row or an element with
 * `data-reorder-row`).
 *
 * @param id The row's id, as in `RowReorder`'s `rows`.
 * @param size `md` where the row's other buttons are full size, so neighbouring buttons share a height (default `sm`).
 */
export function ReorderGrip({ id, size = "sm" }: { id: string; size?: "sm" | "md" }) {
  const context = useContext(ReorderContext);
  if (!context) throw new Error("ReorderGrip needs a RowReorder around it.");
  const { enabled, menuOnly, movable, disabledReason, labelOf, register, menuFor, activeId, endedAt } = context;
  const hasMove = movable.has(id);
  const { attributes, listeners, setNodeRef } = useDraggable({ id, disabled: !enabled || menuOnly || !hasMove });
  const button = useRef<HTMLButtonElement | null>(null);
  const [menu, setMenu] = useState(false);
  const name = labelOf(id);
  const label = enabled ? `Move ${name}` : `Move ${name}: ${disabledReason}`;

  const attach = (element: HTMLButtonElement | null) => {
    button.current = element;
    setNodeRef(element);
  };
  const anchor = useRef<HTMLSpanElement | null>(null);
  useLayoutEffect(() => {
    register(id, (button.current ?? anchor.current)?.closest<HTMLElement>("tr, [data-reorder-row]") ?? null);
    return () => register(id, null);
  }, [id, register, hasMove]);

  if (!hasMove) return <span ref={anchor} className="row-reorder__none" aria-hidden="true" />;

  return (
    <>
      <Tooltip label={label} disabled={menu || activeId !== null}>
        <button
          ref={attach}
          type="button"
          className={`btn btn-icon${size === "sm" ? " btn-sm" : ""} row-reorder__grip${menuOnly ? " row-reorder__grip--menu" : ""}`}
          {...(enabled && !menuOnly ? { ...listeners, "aria-describedby": attributes["aria-describedby"], "aria-roledescription": attributes["aria-roledescription"] } : {})}
          aria-label={label}
          aria-disabled={!enabled || undefined}
          aria-haspopup={enabled ? "menu" : undefined}
          aria-expanded={enabled ? menu : undefined}
          onClick={() => {
            if (!enabled || Date.now() - endedAt.current < 300) return;
            setMenu((open) => !open);
          }}
        >
          <GripVertical aria-hidden="true" />
        </button>
      </Tooltip>
      {menu && (
        <Popover anchorRef={button} fit menu align="start" title={`Move ${name}`} onClose={() => setMenu(false)}>
          <ActionMenuList label={`Move ${name}`} items={menuFor(id)} onSelect={() => setMenu(false)} />
        </Popover>
      )}
    </>
  );
}
