/**
 * Module: hooks/useIsSelectClipped
 *
 * Reports whether a closed `<select>` cuts off the text of its chosen option, so a tooltip with the full text is shown
 * only then (docs/ux-style-guide.md, "Pattern: help on interactive elements"). `useIsClipped` cannot answer this: a
 * select's own scroll width always equals its client width, so the text is measured with a canvas in the select's font
 * against the room between its paddings.
 *
 * Measures after every render and whenever the select resizes. Browser-only (uses `ResizeObserver` and a canvas).
 */
import { useCallback, useLayoutEffect, useRef, useState, type RefObject } from "react";

/** The room a select leaves for its text: its width less its horizontal padding and borders. */
function textRoom(select: HTMLSelectElement, style: CSSStyleDeclaration): number {
  const sides = ["paddingLeft", "paddingRight", "borderLeftWidth", "borderRightWidth"] as const;
  const used = sides.reduce((sum, side) => sum + (Number.parseFloat(style[side]) || 0), 0);
  return select.clientWidth - used;
}

/**
 * Tracks whether the referenced select clips the text of its chosen option.
 *
 * @param text The label of the chosen option.
 * @returns The ref to attach to the select, and whether `text` is currently cut off.
 */
export function useIsSelectClipped(text: string): [RefObject<HTMLSelectElement | null>, boolean] {
  const ref = useRef<HTMLSelectElement>(null);
  const [clipped, setClipped] = useState(false);

  const measure = useCallback(() => {
    const select = ref.current;
    const context = document.createElement("canvas").getContext("2d");
    if (!select || !context) return;
    const style = getComputedStyle(select);
    context.font = style.font;
    setClipped(context.measureText(text).width > textRoom(select, style) + 1);
  }, [text]);

  useLayoutEffect(measure);

  useLayoutEffect(() => {
    const select = ref.current;
    if (!select) return undefined;
    const observer = new ResizeObserver(measure);
    observer.observe(select);
    return () => observer.disconnect();
  }, [measure]);

  return [ref, clipped];
}
