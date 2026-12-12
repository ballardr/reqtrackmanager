/**
 * Module: components/useMovableDialog
 *
 * The position state of a `Modal` that a person can move by its header, so the page behind a large dialog can be seen
 * beside it.
 *
 * Responsibilities:
 * - Hold the dialog's offset from its centred place, apply it to the card as a CSS transform, and keep the card inside
 *   the window with its header always reachable (also after the window is resized).
 * - Move it by a pointer drag that starts on the header (not on a control in it) and by the arrow keys on the move
 *   handle (Shift for a larger step, Home to return to the centre), the single-pointer and keyboard routes WCAG 2.5.7
 *   asks for.
 * - Keep the chosen place for the browser session under the key the dialog names, and use it when the same dialog opens
 *   again; a browser that refuses storage keeps it until the dialog closes.
 * - Not move at phone width: the dialog is full width there and the hook returns no handlers.
 *
 * Design decisions:
 * - The offset is written straight to the card's `style.transform`, never held in React state, so a drag does not render
 *   the dialog's body on every pointer move, and a render of the dialog never replaces the transform.
 * - The offset is relative to the centred place, so a body that grows or shrinks keeps the dialog centred about the same
 *   point.
 * - A dialog without a key is not movable and every other dialog is unchanged.
 *
 * Dependencies: React only; the pointer is followed through window listeners so a drag continues outside the header.
 */
import {
  useEffect, useLayoutEffect, useRef, useSyncExternalStore, type KeyboardEvent, type MutableRefObject, type PointerEvent, type RefObject,
} from "react";

/** Windows no wider than this get a full-width dialog that cannot be moved (the style sheet's phone breakpoint). */
const NARROW_QUERY = "(max-width: 720px)";
const STORAGE_PREFIX = "reqtrack.dialogPlace.";
/** The distance of one arrow key press, and of one with Shift held (pixels). */
const KEY_STEP = 24;
const KEY_STEP_LARGE = 96;
/** The header height kept on screen when the header's own height cannot be read (pixels). */
const HEADER_REACH = 56;
/** What a press on the header starts a drag from: anything that is not a control or text a person works with. */
const CONTROLS = "button, a, input, select, textarea, [role=button], [role=menuitem], [contenteditable=true]";

/** A dialog's distance from its centred place (pixels). */
interface Place {
  x: number;
  y: number;
}

const subscribeNarrow = (notify: () => void) => {
  const query = window.matchMedia(NARROW_QUERY);
  query.addEventListener("change", notify);
  return () => query.removeEventListener("change", notify);
};
const isNarrow = () => window.matchMedia(NARROW_QUERY).matches;

/** @returns The place the browser session kept for `key`, or the centre. */
function readKept(key: string): Place {
  try {
    const value = JSON.parse(window.sessionStorage.getItem(STORAGE_PREFIX + key) ?? "null") as Partial<Place> | null;
    if (value && Number.isFinite(value.x) && Number.isFinite(value.y)) return { x: Number(value.x), y: Number(value.y) };
  } catch {
    // Unreadable or unavailable storage: the dialog opens centred.
  }
  return { x: 0, y: 0 };
}

/** Keeps `place` for `key` for the session; ignores a browser that refuses storage. */
function keep(key: string, place: Place): void {
  try {
    window.sessionStorage.setItem(STORAGE_PREFIX + key, JSON.stringify(place));
  } catch {
    // The place then lasts only until the dialog closes.
  }
}

/**
 * @param card The dialog card, drawn at `current` from its centred place.
 * @param want The offset asked for.
 * @param current The offset the card is drawn at now.
 * @returns `want` moved so the card is inside the window horizontally and its header is inside it vertically.
 */
function clampPlace(card: HTMLElement, want: Place, current: Place): Place {
  const box = card.getBoundingClientRect();
  const header = card.querySelector<HTMLElement>(".dialog-header")?.offsetHeight ?? HEADER_REACH;
  const left = box.left - current.x;
  const top = box.top - current.y;
  const within = (value: number, low: number, high: number) => (high < low ? 0 : Math.min(Math.max(value, low), high));
  return {
    x: within(want.x, -left, window.innerWidth - (left + box.width)),
    y: within(want.y, -top, window.innerHeight - header - top),
  };
}

/**
 * Moves the card to `want` (kept inside the window), records where it is and, when asked, keeps the place for the session.
 *
 * @param element The dialog card.
 * @param held Holds the offset the card is drawn at now.
 * @param want The offset asked for.
 * @param key The dialog's name, for keeping the place.
 * @param remember Whether to keep the place for the session (not while a drag is under way).
 */
function applyPlace(element: HTMLElement, held: MutableRefObject<Place>, want: Place, key: string | undefined, remember: boolean): void {
  const next = clampPlace(element, want, held.current);
  held.current = next;
  element.style.transform = next.x === 0 && next.y === 0 ? "" : `translate(${next.x}px, ${next.y}px)`;
  if (remember && key !== undefined) keep(key, next);
}

/** What the dialog's header and move handle are given while the dialog can be moved. */
export interface MovableDialog {
  /** For the header row: starts a drag from a press that is not on a control. */
  onHeaderPointerDown: (event: PointerEvent<HTMLElement>) => void;
  /** For the move handle: the arrow keys move the dialog, Home returns it to the centre. */
  onHandleKeyDown: (event: KeyboardEvent<HTMLElement>) => void;
}

/**
 * @param key Names the dialog, so its place is kept for the session; omit it for a dialog that cannot be moved.
 * @returns `card`, the ref to put on the dialog card (the hook owns it, so it may set the card's transform), and `move`,
 *   the handlers for the header and the move handle, or `null` when the dialog is not movable (no key, or a phone-width
 *   window).
 */
export function useMovableDialog(key: string | undefined): { card: RefObject<HTMLDivElement | null>; move: MovableDialog | null } {
  const card = useRef<HTMLDivElement>(null);
  const narrow = useSyncExternalStore(subscribeNarrow, isNarrow, () => false);
  const enabled = key !== undefined && !narrow;
  const place = useRef<Place>({ x: 0, y: 0 });

  // The kept place is applied before the first paint, so the dialog never shows centred and then jumps.
  useLayoutEffect(() => {
    const element = card.current;
    if (!element) return;
    if (!enabled) {
      element.style.transform = "";
      place.current = { x: 0, y: 0 };
      return;
    }
    applyPlace(element, place, readKept(key as string), undefined, false);
  }, [card, enabled, key]);

  useEffect(() => {
    if (!enabled) return undefined;
    const onResize = () => {
      if (card.current) applyPlace(card.current, place, place.current, key, false);
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, [card, enabled, key]);

  const onHeaderPointerDown = (event: PointerEvent<HTMLElement>) => {
    const element = card.current;
    if (!element || event.button !== 0 || (event.target as Element).closest(CONTROLS)) return;
    const start = { x: event.clientX, y: event.clientY, from: place.current };
    element.classList.add("is-moving");
    const onMove = (move: globalThis.PointerEvent) => {
      applyPlace(element, place, { x: start.from.x + move.clientX - start.x, y: start.from.y + move.clientY - start.y }, key, false);
    };
    const onEnd = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onEnd);
      window.removeEventListener("pointercancel", onEnd);
      element.classList.remove("is-moving");
      applyPlace(element, place, place.current, key, true);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onEnd);
    window.addEventListener("pointercancel", onEnd);
  };

  const onHandleKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    const element = card.current;
    if (!element) return;
    const step = event.shiftKey ? KEY_STEP_LARGE : KEY_STEP;
    const { x, y } = place.current;
    const moves: Record<string, Place> = {
      ArrowLeft: { x: x - step, y }, ArrowRight: { x: x + step, y },
      ArrowUp: { x, y: y - step }, ArrowDown: { x, y: y + step }, Home: { x: 0, y: 0 },
    };
    const next = moves[event.key];
    if (!next) return;
    event.preventDefault();
    applyPlace(element, place, next, key, true);
  };

  return { card, move: enabled ? { onHeaderPointerDown, onHandleKeyDown } : null };
}
