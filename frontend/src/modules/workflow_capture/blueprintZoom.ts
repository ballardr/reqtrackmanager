/**
 * Module: modules/workflow_capture/blueprintZoom
 *
 * The zoom rules of the service blueprint grid: pure functions, no React, so the grid and its tests share one rule.
 *
 * Responsibilities: the zoom limits, one zoom step in or out, the zoom that fits the whole grid in a view, the zoom a
 * pinch asks for, and how far the view scrolls so the point under the pointer stays under it.
 *
 * Design decisions: a zoom is a multiplier of the grid's own size (1 is the size a download is drawn at), kept to two
 * decimals so repeated steps return to the same values. Fitting never enlarges a grid that already fits and rounds
 * down, so the grid never ends a pixel past the view.
 */

export const ZOOM_MIN = 0.25;
export const ZOOM_MAX = 2;
/** The factor of one step with the buttons or the keys. */
const STEP = 1.25;

/** @param zoom A zoom. @returns It held between the limits and rounded to two decimals. */
export function clampZoom(zoom: number): number {
  if (!Number.isFinite(zoom)) return 1;
  return Math.round(Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, zoom)) * 100) / 100;
}

/**
 * @param zoom The current zoom.
 * @param direction 1 to zoom in, -1 to zoom out.
 * @returns The zoom one step further, never past a limit.
 */
export function stepZoom(zoom: number, direction: 1 | -1): number {
  return clampZoom(direction === 1 ? zoom * STEP : zoom / STEP);
}

/**
 * @param zoom The zoom when a pinch started.
 * @param delta A wheel event's `deltaY` with the Control key held (a pinch on a trackpad sends small values, a wheel large
 *   ones); a negative value spreads the fingers and zooms in.
 * @returns The zoom the pinch asks for.
 */
export function pinchZoom(zoom: number, delta: number): number {
  // A wheel's steps are of 100 or more; a trackpad's are of a few. Both are held to a step this size so one turn of a wheel
  // is not a leap.
  const bounded = Math.max(-40, Math.min(40, delta));
  return clampZoom(zoom * Math.exp(-bounded * 0.01));
}

/**
 * @param width The grid's width at zoom 1.
 * @param height The grid's height at zoom 1.
 * @param viewWidth The room the grid may use across.
 * @param viewHeight The room the grid may use down.
 * @returns The largest zoom, 1 at most, at which the whole grid is in view.
 */
export function fitZoom(width: number, height: number, viewWidth: number, viewHeight: number): number {
  if (width <= 0 || height <= 0 || viewWidth <= 0 || viewHeight <= 0) return 1;
  const fits = Math.min(1, viewWidth / width, viewHeight / height);
  return Math.max(ZOOM_MIN, Math.floor(fits * 100) / 100);
}

/**
 * How far to scroll after a zoom change so the grid point that was under the pointer is still under it.
 *
 * @param edge The grid's left (or top) edge on the screen after the change.
 * @param pointer The pointer's coordinate on the screen, across (or down).
 * @param point The grid coordinate under the pointer, in the grid's own units, before the change.
 * @param zoom The zoom after the change.
 * @returns The distance to add to the view's scroll position.
 */
export function scrollToKeepPoint(edge: number, pointer: number, point: number, zoom: number): number {
  return edge - (pointer - point * zoom);
}
