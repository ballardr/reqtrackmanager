/**
 * Module: components/SidePanelResizeHandle
 *
 * The drag handle on the left edge of a resizable `SidePanel`.
 *
 * - The handle is a vertical `separator` that can be focused: arrow keys change the width (Shift for a larger step), Home and
 *   End go to the smallest and largest width, and its value is announced through `aria-valuenow` and `aria-valuetext`.
 * - A panel is anchored to the right edge, so moving the left edge to the left makes it wider.
 * - The width itself (limits, session memory) is `usePanelWidth`.
 *
 * Dependencies: React only; the pointer is followed through window listeners so a drag continues outside the handle.
 */
import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";

import type { PanelWidth } from "./usePanelWidth";

/** The width change of one arrow key press, and of one with Shift held (pixels). */
const KEY_STEP = 24;
const KEY_STEP_LARGE = 96;

/**
 * The separator drawn along the panel's left edge.
 *
 * @param panel The panel's width state from `usePanelWidth`.
 * @param label The accessible name (for example "Resize panel").
 */
export function SidePanelResizeHandle({ panel, label }: { panel: PanelWidth; label: string }) {
  const [dragging, setDragging] = useState(false);
  const drag = useRef<{ x: number; width: number; last: number } | null>(null);
  const { width, min, max, setWidth } = panel;

  const onPointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) return;
    event.preventDefault();
    drag.current = { x: event.clientX, width, last: width };
    setDragging(true);
  };

  useEffect(() => {
    if (!dragging) return undefined;
    const onMove = (event: globalThis.PointerEvent) => {
      const start = drag.current;
      if (!start) return;
      start.last = start.width + (start.x - event.clientX);
      setWidth(start.last, { keepIt: false });
    };
    const onEnd = () => {
      const start = drag.current;
      drag.current = null;
      setDragging(false);
      if (start) setWidth(start.last);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onEnd);
    window.addEventListener("pointercancel", onEnd);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onEnd);
      window.removeEventListener("pointercancel", onEnd);
    };
  }, [dragging, setWidth]);

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const step = event.shiftKey ? KEY_STEP_LARGE : KEY_STEP;
    let next: number | null = null;
    if (event.key === "ArrowLeft") next = width + step;
    else if (event.key === "ArrowRight") next = width - step;
    else if (event.key === "Home") next = min;
    else if (event.key === "End") next = max;
    if (next === null) return;
    event.preventDefault();
    setWidth(next);
  };

  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label={label}
      aria-valuemin={min}
      aria-valuemax={max}
      aria-valuenow={Math.round(width)}
      aria-valuetext={`${Math.round(width)} pixels wide`}
      tabIndex={0}
      className={`side-panel-resize-handle${dragging ? " is-dragging" : ""}`}
      onPointerDown={onPointerDown}
      onKeyDown={onKeyDown}
    />
  );
}
