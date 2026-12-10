/**
 * Module: modules/workflow_capture/CanvasEditorPopover
 *
 * The popover that holds the editor of an element opened on a diagram (the BPMN canvas or the Service blueprint grid),
 * anchored to that element.
 *
 * Responsibilities:
 * - Find the element in the diagram by a CSS selector, waiting a few frames for one that is drawn after the selection (a
 *   step just added), and anchor the shared `Popover` to it: to the element's box, or to a point inside it for a shape too
 *   large to point at (a pool, a connection).
 * - Close when the element cannot be found. A view closes the editor of an element that was deleted or undone.
 * - Return the focus to the element when the editor closes by Escape, Close or a press outside.
 *
 * Design decisions:
 * - The anchor is looked up again every time the popover is placed, and the popover is told when the element resizes or
 *   is moved by the diagram's layout (an edit in the editor), so it stays on the element. A pan or zoom of the diagram is not followed: the view closes the editor at
 *   the first pan or zoom gesture (`onClose`), so the popover never points at the wrong place.
 * - A point anchor is kept as an offset from the element's corner, so it stays on the element when the page scrolls.
 * - The body is as wide as a form needs (up to 28rem and the window); the shared popover caps its height and scrolls
 *   inside itself, and a picker or dialog opened from the editor is a later portal, so a press in it is not "outside".
 *
 * External dependencies: `Popover`.
 */
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { Popover, type PopoverAnchor } from "../../components/Popover";
import { useLatest } from "../../hooks/useLatest";

/** How many animation frames to wait for the element to be drawn before giving up. */
const FIND_FRAMES = 30;

/** The box reported before the element has ever been seen. */
const NOWHERE = { left: 0, right: 0, top: 0, bottom: 0, width: 0, height: 0 };

/** Where inside the element the popover points: an offset from its top-left corner in pixels, or the middle of its visible part. */
export type AnchorPoint = { dx: number; dy: number } | "centre";

/**
 * @param root The element holding the diagram; the selectors are looked up inside it.
 * @param selectors CSS selectors for the element, tried in order; the first that matches is used.
 * @param point Where in the element to point; omit to point at its box.
 * @param title The popover's accessible name.
 * @param onClose Called when the editor is to close (Escape, a press outside, the element gone).
 * @param children The editor.
 */
export function CanvasEditorPopover({
  root, selectors, point, title, onClose, children,
}: {
  root: HTMLElement | null;
  selectors: readonly string[];
  point?: AnchorPoint;
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const [found, setFound] = useState(false);
  const selectorKey = selectors.join("\n");
  const pointKey = JSON.stringify(point ?? null);
  const wanted = useMemo(() => selectorKey.split("\n"), [selectorKey]);
  const latest = useLatest({ onClose });
  const offset = useRef<{ dx: number; dy: number } | null>(null);
  // Where the element was last seen, which a redraw that replaces it for a frame (a connection made explicit) falls back on.
  const lastBox = useRef<DOMRect | null>(null);

  /** The element now: the first selector that matches. */
  const lookup = useCallback((): HTMLElement | null => {
    if (!root) return null;
    for (const selector of wanted) {
      const element = root.querySelector<HTMLElement>(selector);
      if (element) return element;
    }
    return null;
  }, [root, wanted]);

  // The element may be drawn a frame after the selection; wait for it, then close if it never appears. The search runs
  // again only when what the element is selected by changes.
  useEffect(() => {
    let frame = 0;
    let tries = 0;
    const find = () => {
      const element = lookup();
      if (element && root) {
        const at = JSON.parse(pointKey) as AnchorPoint | null;
        if (at === "centre") {
          const rect = element.getBoundingClientRect();
          const view = root.getBoundingClientRect();
          offset.current = {
            dx: (Math.max(rect.left, view.left) + Math.min(rect.right, view.right)) / 2 - rect.left,
            dy: (Math.max(rect.top, view.top) + Math.min(rect.bottom, view.bottom)) / 2 - rect.top,
          };
        } else {
          offset.current = at;
        }
        setFound(true);
      } else if (tries++ < FIND_FRAMES) {
        frame = requestAnimationFrame(find);
      } else {
        latest.current.onClose();
      }
    };
    frame = requestAnimationFrame(find);
    return () => cancelAnimationFrame(frame);
  }, [latest, lookup, pointKey, root]);

  const anchorRef = useMemo(() => {
    const anchor: PopoverAnchor = {
      getBoundingClientRect: () => {
        const now = lookup()?.getBoundingClientRect();
        if (now) lastBox.current = now;
        const box = lastBox.current ?? NOWHERE;
        const at = offset.current;
        if (!at) return box;
        const x = box.left + at.dx;
        const y = box.top + at.dy;
        return { left: x, right: x, top: y, bottom: y, width: 0, height: 0 };
      },
      contains: (node) => lookup()?.contains(node) ?? false,
      focus: () => lookup()?.focus({ preventScroll: true }),
      observe: (notify) => {
        const element = lookup();
        if (!element) return () => undefined;
        const watch = new ResizeObserver(notify);
        const redraw = new MutationObserver(notify);
        watch.observe(element);
        redraw.observe(element, { attributes: true, attributeFilter: ["style", "class"] });
        return () => { watch.disconnect(); redraw.disconnect(); };
      },
    };
    return { current: anchor };
  }, [lookup]);

  if (!found) return null;
  const close = () => {
    lookup()?.focus({ preventScroll: true });
    onClose();
  };
  return (
    <Popover anchorRef={anchorRef} title={title} onClose={close} fit align="start">
      <div style={{ width: "min(28rem, calc(100vw - 3rem))", minWidth: 0 }}>{children}</div>
    </Popover>
  );
}
