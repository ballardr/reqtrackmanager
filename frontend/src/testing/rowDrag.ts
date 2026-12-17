/**
 * Module: testing/rowDrag
 *
 * Story helper for the row-reorder control (`components/RowReorder`): drags a row's grip with one real pointer sequence.
 *
 * Responsibilities:
 * - `dragGripTo`: press on the grip, a first move past the drag distance, the move to a point, then release (or not).
 *
 * Design decisions:
 * - One `userEvent.pointer` call holds the whole sequence, so the pressed button is never lost between calls, and a drag is
 *   exercised the way a pointer makes it: a synthetic drop event would pass while a real press-move-release failed.
 *
 * External dependencies: `storybook/test`.
 */
import { userEvent } from "storybook/test";

/**
 * @param handle The row's grip.
 * @param x The pointer's x at the drop, in viewport coordinates.
 * @param y The pointer's y at the drop, in viewport coordinates.
 * @param release False leaves the row lifted and the button down, to read the line before dropping.
 */
export async function dragGripTo(handle: HTMLElement, x: number, y: number, release = true): Promise<void> {
  const box = handle.getBoundingClientRect();
  const startX = box.left + box.width / 2;
  const startY = box.top + box.height / 2;
  await userEvent.pointer([
    { keys: "[MouseLeft>]", target: handle, coords: { clientX: startX, clientY: startY } },
    { target: handle, coords: { clientX: startX + 8, clientY: startY + 8 } },
    { target: handle, coords: { clientX: x, clientY: y } },
    ...(release ? [{ keys: "[/MouseLeft]", target: handle, coords: { clientX: x, clientY: y } }] : []),
  ]);
}
