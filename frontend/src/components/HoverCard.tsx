/**
 * Module: components/HoverCard
 *
 * A small read-only card that opens beside a trigger on hover, keyboard focus or tap, for a few facts about what the
 * trigger names (a person). It is the richer sibling of `Tooltip`: the card holds structured content, stays open while the
 * pointer is on it, and is dismissed with Escape.
 *
 * Responsibilities:
 * - Open after a short hover (so moving across a table does not flash cards), at once on keyboard focus, and pinned on a
 *   click or tap (Enter or Space on keyboard focus); close on leaving, blur, Escape or a press outside while pinned.
 * - Render the card in a portal at a fixed position under (or over) the trigger, kept inside the viewport.
 * - Keep one card open at a time.
 *
 * Design decisions:
 * - A pointer move between the trigger and the card does not count as leaving: React reports a leave from the portalled card
 *   whenever the pointer is on the trigger's own content, so the target of every leave is checked.
 * - The card has no focusable content, so focus never leaves the trigger and the trigger closes it on blur.
 * - `card` is a render function called only while open, so what it loads is requested on demand, never per row.
 * - The trigger is the wrapper element itself (`className` and `style` apply to it), so it takes the place of the markup it
 *   replaces and does not change the shape of a row or cell. Its box places the card, so a trigger that holds a block or
 *   flex child is `display: flex` (an inline box would be measured as one line).
 *
 * Dependencies: React portals; `.hover-card` in `styles/theme.css`.
 */
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { createPortal } from "react-dom";

const OPEN_DELAY_MS = 350;
const CLOSE_DELAY_MS = 150;
const VIEWPORT_MARGIN_PX = 8;
const GAP_PX = 6;

/** Closes whichever card is open, so opening another leaves only one. */
let closeOpenCard: (() => void) | null = null;

/**
 * @param card Renders the card's content; called only while the card is open.
 * @param children The trigger's content.
 * @param focusable Whether the trigger takes keyboard focus and pins on a click or tap. Pass false for a list option, which
 *   keyboard users reach through the list itself and whose click chooses it; the card then opens on hover only.
 * @param focusWithin For a trigger that is not focusable itself but holds a control that is (a row's name button, whose
 *   click does something else): the card also opens while focus is on a control inside it and closes when focus leaves.
 *   It does not pin on a click, so the control's own action is not changed.
 * @param suspended Whether the card is withheld (not drawn) although it would open, for a trigger whose own control opens a
 *   fuller surface in the card's place; the card returns once `suspended` is false.
 * @param className / style Applied to the trigger element.
 */
export function HoverCard({
  card, children, focusable = true, focusWithin = false, suspended = false, className, style,
}: {
  card: () => ReactNode; children: ReactNode; focusable?: boolean; focusWithin?: boolean; suspended?: boolean; className?: string;
  style?: CSSProperties;
}) {
  const [open, setOpen] = useState(false);
  const [pinned, setPinned] = useState(false);
  const [position, setPosition] = useState<{ top: number; left: number } | null>(null);
  const triggerRef = useRef<HTMLSpanElement>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const timer = useRef<number | undefined>(undefined);
  const cardId = useId();

  const clearTimer = useCallback(() => window.clearTimeout(timer.current), []);

  const close = useCallback(() => {
    clearTimer();
    setOpen(false);
    setPinned(false);
    setPosition(null);
  }, [clearTimer]);

  function show() {
    clearTimer();
    if (closeOpenCard && closeOpenCard !== close) closeOpenCard();
    closeOpenCard = close;
    setOpen(true);
  }

  function showSoon() {
    clearTimer();
    if (!open) timer.current = window.setTimeout(show, OPEN_DELAY_MS);
  }

  /** Whether the pointer went from the trigger to its card or back, which is not leaving the card's area. */
  function movedWithin(event: { relatedTarget: EventTarget | null }): boolean {
    const to = event.relatedTarget;
    return to instanceof Node && (!!triggerRef.current?.contains(to) || !!cardRef.current?.contains(to));
  }

  function closeSoon() {
    clearTimer();
    if (!pinned) timer.current = window.setTimeout(close, CLOSE_DELAY_MS);
  }

  function togglePinned() {
    if (pinned) {
      close();
      return;
    }
    show();
    setPinned(true);
  }

  useEffect(() => () => {
    clearTimer();
    if (closeOpenCard === close) closeOpenCard = null;
  }, [clearTimer, close]);

  const shown = open && !suspended;

  useLayoutEffect(() => {
    if (!shown) return;
    function measure() {
      const trigger = triggerRef.current;
      const box = cardRef.current;
      if (!trigger || !box) return;
      const anchor = trigger.getBoundingClientRect();
      const size = box.getBoundingClientRect();
      const left = Math.max(VIEWPORT_MARGIN_PX, Math.min(anchor.left, window.innerWidth - size.width - VIEWPORT_MARGIN_PX));
      const below = anchor.bottom + GAP_PX;
      const top = below + size.height + VIEWPORT_MARGIN_PX > window.innerHeight
        ? Math.max(VIEWPORT_MARGIN_PX, anchor.top - size.height - GAP_PX)
        : below;
      setPosition({ top, left });
    }
    measure();
    const box = cardRef.current;
    const observer = box && typeof ResizeObserver !== "undefined" ? new ResizeObserver(measure) : null;
    if (box) observer?.observe(box);
    window.addEventListener("resize", measure);
    window.addEventListener("scroll", measure, true);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", measure);
      window.removeEventListener("scroll", measure, true);
    };
  }, [shown]);

  useEffect(() => {
    if (!shown) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== "Escape") return;
      event.stopPropagation();
      close();
    }
    // Captured so the Escape that dismisses a card does not also close a dialog around it; works whether the card opened by
    // hover or focus.
    document.addEventListener("keydown", onKeyDown, true);
    return () => document.removeEventListener("keydown", onKeyDown, true);
  }, [shown, close]);

  useEffect(() => {
    if (!pinned) return;
    function onPointerDown(event: PointerEvent) {
      const target = event.target as Node;
      if (triggerRef.current?.contains(target) || cardRef.current?.contains(target)) return;
      close();
    }
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [pinned, close]);

  return (
    <span
      ref={triggerRef}
      className={className}
      style={style}
      tabIndex={focusable ? 0 : undefined}
      aria-describedby={shown ? cardId : undefined}
      onMouseEnter={showSoon}
      onMouseLeave={(event) => { if (!movedWithin(event)) closeSoon(); }}
      onFocus={focusable || focusWithin ? show : undefined}
      onBlur={focusable || focusWithin ? close : undefined}
      onClick={focusable ? togglePinned : undefined}
      onKeyDown={(event) => {
        if ((event.key === "Enter" || event.key === " ") && focusable && event.target === event.currentTarget) {
          event.preventDefault();
          togglePinned();
        }
      }}
    >
      {children}
      {shown && createPortal(
        <div
          ref={cardRef}
          id={cardId}
          role="tooltip"
          className="hover-card"
          style={{ top: position?.top ?? 0, left: position?.left ?? 0, visibility: position ? "visible" : "hidden" }}
          onMouseEnter={clearTimer}
          onMouseLeave={(event) => { if (!movedWithin(event)) closeSoon(); }}
        >
          {card()}
        </div>,
        document.body,
      )}
    </span>
  );
}
