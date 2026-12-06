/**
 * Module: hooks/useContainerWidth
 *
 * Reports the width of an element's own box, kept live with a `ResizeObserver`, so a layout can switch on the room it
 * is given (a panel narrowed by the admin menu) and not on the window's width. Browser-only.
 *
 * The first measure happens before the browser paints (`useLayoutEffect`), so the layout never flashes in the wrong mode.
 */
import { useLayoutEffect, useRef, useState, type RefObject } from "react";

/**
 * @returns The ref to attach to the element, and its content width in pixels (null until measured).
 */
export function useContainerWidth<T extends HTMLElement>(): [RefObject<T | null>, number | null] {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState<number | null>(null);

  useLayoutEffect(() => {
    const element = ref.current;
    if (!element) return undefined;
    setWidth(element.getBoundingClientRect().width);
    // Reported on the next frame: a change of mode resizes the observed element, and reporting inside the observer's own
    // pass is what the browser reports as a resize loop.
    let frame = 0;
    const observer = new ResizeObserver((entries) => {
      const next = entries[0]?.contentRect.width ?? element.getBoundingClientRect().width;
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => setWidth(next));
    });
    observer.observe(element);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
    };
  }, []);

  return [ref, width];
}
