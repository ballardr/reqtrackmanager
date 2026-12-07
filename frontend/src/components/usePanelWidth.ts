/**
 * Module: components/usePanelWidth
 *
 * The width state of a resizable `SidePanel`: limits (a minimum and the window's width), following the window when it is resized,
 * and keeping the chosen width for the browser session under the key the panel names (`sessionStorage`; a browser without it keeps
 * the width until the panel closes). The handle that changes it is `SidePanelResizeHandle`.
 */
import { useCallback, useEffect, useState } from "react";

/** The narrowest a resizable panel becomes (pixels), unless the window itself is narrower. */
export const PANEL_MIN_WIDTH = 320;

const STORAGE_PREFIX = "reqtrack.sidePanelWidth.";

/** @returns The width the browser session kept for `key`, or `null` when none was chosen or storage is unavailable. */
function readKept(key: string): number | null {
  try {
    const value = Number(window.sessionStorage.getItem(STORAGE_PREFIX + key));
    return Number.isFinite(value) && value > 0 ? value : null;
  } catch {
    return null;
  }
}

/** Keeps `width` for `key` for the session; ignores a browser that refuses storage. */
function keep(key: string, width: number): void {
  try {
    window.sessionStorage.setItem(STORAGE_PREFIX + key, String(Math.round(width)));
  } catch {
    // The width then lasts only until the panel closes.
  }
}

/** The window's width, kept current through its resize event. */
function useWindowWidth(): number {
  const [width, setWidth] = useState(() => window.innerWidth);
  useEffect(() => {
    const onResize = () => setWidth(window.innerWidth);
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);
  return width;
}

/** What `usePanelWidth` returns: the width to draw and the handle's limits and callbacks. */
export interface PanelWidth {
  /** The width to draw (pixels), within the limits. */
  width: number;
  min: number;
  max: number;
  /** Sets the width (clamped) and keeps it for the session. */
  setWidth: (next: number, options?: { keepIt?: boolean }) => void;
}

/**
 * Holds a resizable panel's width.
 *
 * @param key Names the panel, so its chosen width is kept for the session and found again when it reopens.
 * @param initial The width used until a width was chosen (pixels).
 * @returns The width to draw, its limits (the minimum and the window's width) and the setter.
 */
export function usePanelWidth(key: string, initial: number): PanelWidth {
  const windowWidth = useWindowWidth();
  const [chosen, setChosen] = useState<number>(() => readKept(key) ?? initial);
  const max = windowWidth;
  const min = Math.min(PANEL_MIN_WIDTH, windowWidth);
  const clamp = useCallback((value: number) => Math.min(Math.max(value, min), max), [min, max]);
  const setWidth = useCallback((next: number, options?: { keepIt?: boolean }) => {
    const value = clamp(next);
    setChosen(value);
    if (options?.keepIt !== false) keep(key, value);
  }, [clamp, key]);
  return { width: clamp(chosen), min, max, setWidth };
}
