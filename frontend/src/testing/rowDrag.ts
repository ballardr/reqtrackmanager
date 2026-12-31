/**
 * Module: testing/rowDrag
 *
 * Story helper for the row-reorder control (`components/RowReorder`): drags a row's grip with one real pointer sequence.
 *
 * Responsibilities:
 * - `chooseMove`: open a row's grip menu and choose one of its one-step moves.
 * - `dragGripTo`: press on the grip, a first move past the drag distance, the move to a point, then release (or not).
 * - `touchDragGripTo`: the same with a finger, which rests on the grip until the row lifts.
 *
 * Design decisions:
 * - One `userEvent.pointer` call holds the whole sequence, so the pressed button is never lost between calls, and a drag is
 *   exercised the way a pointer makes it: a synthetic drop event would pass while a real press-move-release failed.
 *
 * External dependencies: `storybook/test`.
 */
import { fireEvent, userEvent, waitFor, within } from "storybook/test";

/**
 * Opens the menu of a row's grip and chooses a move. The menu is drawn in the document's body.
 *
 * @param scope Where the row is.
 * @param row The row's name, as its grip carries it ("Move <row>").
 * @param move The menu row's words.
 */
export async function chooseMove(scope: HTMLElement, row: string, move: "Move up" | "Move down"): Promise<void> {
  await userEvent.click(await within(scope).findByRole("button", { name: `Move ${row}` }));
  await userEvent.click(await within(document.body).findByRole("menuitem", { name: move }));
}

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

/**
 * Drags a row's grip with a finger: a press that rests until the row lifts, a move to a point, then release.
 *
 * @param handle The row's grip.
 * @param x The finger's x at the drop, in viewport coordinates.
 * @param y The finger's y at the drop, in viewport coordinates.
 */
export async function touchDragGripTo(handle: HTMLElement, x: number, y: number): Promise<void> {
  const box = handle.getBoundingClientRect();
  const at = (clientX: number, clientY: number) => {
    const touch = new Touch({ identifier: 1, target: handle, clientX, clientY });
    return { touches: [touch], targetTouches: [touch], changedTouches: [touch] };
  };
  const [startX, startY] = [box.left + box.width / 2, box.top + box.height / 2];
  await fireEvent.touchStart(handle, at(startX, startY));
  await waitFor(() => {
    if (!handle.ownerDocument.querySelector(".row-reorder__chip")) throw new Error("The row is not lifted yet.");
  });
  // A browser sends a pointer event beside each touch event.
  for (const [clientX, clientY] of [[startX, startY + 8], [x, y]]) {
    await fireEvent.pointerMove(handle, { clientX, clientY, pointerType: "touch" });
    await fireEvent.touchMove(handle, at(clientX, clientY));
  }
  await fireEvent.touchEnd(handle, { touches: [], targetTouches: [], changedTouches: at(x, y).changedTouches });
}
