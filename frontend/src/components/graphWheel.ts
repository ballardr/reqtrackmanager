/**
 * Module: components/graphWheel
 *
 * The wheel rule of the shared graph canvas: pure functions, no React, so the canvas and its tests share one rule.
 *
 * Responsibilities: read how far a wheel event asks the canvas to pan sideways. A two-finger swipe across a trackpad
 * (or Shift with a wheel) arrives as a wheel event whose horizontal movement dominates; it pans the canvas. Every
 * other wheel event is left to the canvas's own zoom, which includes a trackpad pinch (browsers send it as a wheel
 * event with the Control key set).
 *
 * Design decisions: a mostly vertical swipe keeps zooming, so a diagonal swipe never pans by accident; the pan is in
 * screen pixels so it follows the fingers at any zoom.
 */

/** The parts of a wheel event the rule reads. */
export interface WheelLike {
  deltaX: number;
  deltaY: number;
  deltaMode: number;
  ctrlKey: boolean;
  metaKey: boolean;
}

/** Pixels in one line of a line-mode wheel event (Firefox with a mouse), and in one page of a page-mode event. */
const LINE_PIXELS = 20;
const PAGE_PIXELS = 400;

/**
 * @param event A wheel event.
 * @returns The distance in screen pixels the content moves left for a positive value (right for a negative one), or
 *   `null` when the event is not a sideways pan (a pinch, a vertical wheel, no movement).
 */
export function sidewaysPan(event: WheelLike): number | null {
  if (event.ctrlKey || event.metaKey) return null;
  if (event.deltaX === 0 || Math.abs(event.deltaX) <= Math.abs(event.deltaY)) return null;
  const unit = event.deltaMode === 1 ? LINE_PIXELS : event.deltaMode === 2 ? PAGE_PIXELS : 1;
  return event.deltaX * unit;
}
