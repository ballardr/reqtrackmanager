/**
 * Module: components/graphPinScale
 *
 * The size rule of a graph canvas pin that follows the diagram's zoom: a pure function, no React, so the canvas, the
 * service blueprint grid and their tests share one rule.
 *
 * Responsibilities: turn a zoom into the scale a pin is drawn at, or into "not offered" when the diagram is zoomed out
 * too far for the pin to stay legible and clear of the steps beside it.
 *
 * Design decisions: a pin that sets no `GraphPinScaling` keeps one screen size at every zoom (a comment must stay
 * readable). A scaling pin is drawn at full size from zoom 1 upward, shrinks in a straight line to `minScale` at
 * `hideBelowZoom` and is not drawn below it. The minimum keeps the marker large enough to read, and the consumer widens its
 * hit area to the minimum target size.
 */

/** How a pin's size follows the zoom; omitted on a pin that keeps one screen size. */
export interface GraphPinScaling {
  /** The zoom below which the pin is not drawn. */
  hideBelowZoom: number;
  /** The scale, between 0 and 1, the pin has at `hideBelowZoom`. */
  minScale: number;
}

/**
 * @param zoom The diagram's zoom, 1 for its own size.
 * @param scaling The pin's scaling rule; omit for a pin that keeps its size.
 * @returns The scale to draw the pin at (1 is full size), or null when the pin is not offered at this zoom.
 */
export function pinScale(zoom: number, scaling?: GraphPinScaling): number | null {
  if (!scaling) return 1;
  if (zoom < scaling.hideBelowZoom) return null;
  if (zoom >= 1) return 1;
  const span = 1 - scaling.hideBelowZoom;
  if (span <= 0) return 1;
  return scaling.minScale + (1 - scaling.minScale) * ((zoom - scaling.hideBelowZoom) / span);
}
