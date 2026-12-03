/**
 * Module: testing/graphDrawing
 *
 * Story helpers for drawing a line on the graph canvas with the pointer: waiting for the canvas view to settle, finding a
 * box's attach point and pressing from one point to a place. Shared by the canvas stories and the stories of the editors
 * built on it.
 *
 * Dependencies: `storybook/test` (`userEvent`).
 */
import { userEvent } from "storybook/test";

/** Waits until the opening fit has finished moving the view, so a box's measured place is where it stays. */
export async function settled(root: HTMLElement): Promise<void> {
  const transform = () => (root.querySelector(".react-flow__viewport") as HTMLElement | null)?.style.transform ?? "";
  let last = "";
  for (let tries = 0; tries < 40; tries += 1) {
    const now = transform();
    if (now !== "" && now === last) return;
    last = now;
    await new Promise((resolve) => setTimeout(resolve, 120));
  }
}

/** The centre of an element on the screen. */
export const centreOf = (el: Element): { clientX: number; clientY: number } => {
  const r = el.getBoundingClientRect();
  return { clientX: r.left + r.width / 2, clientY: r.top + r.height / 2 };
};

/** A box's attach-point handle by attach point (`top`, `right`, `bottom`, `left`, ...). */
export const handleOf = (node: HTMLElement, point: string): HTMLElement =>
  node.querySelector(`.react-flow__handle[data-handleid="${point}"]`) as HTMLElement;

/**
 * Presses an attach point of `node`, moves to `to` and releases there.
 *
 * @param root The canvas container.
 * @param node The box the line starts from.
 * @param point The attach point pressed.
 * @param to Where the pointer is released, in screen coordinates.
 * @param target The element released on (the pane when omitted).
 */
export async function drawFrom(root: HTMLElement, node: HTMLElement, point: string, to: { clientX: number; clientY: number }, target?: Element): Promise<void> {
  const handle = handleOf(node, point);
  const origin = centreOf(handle);
  const pane = root.querySelector(".react-flow__pane") as HTMLElement;
  await userEvent.pointer([
    { keys: "[MouseLeft>]", target: handle, coords: origin },
    { target: pane, coords: { clientX: (origin.clientX + to.clientX) / 2, clientY: (origin.clientY + to.clientY) / 2 } },
    { target: target ?? pane, coords: to },
    { keys: "[/MouseLeft]", target: target ?? pane, coords: to },
  ]);
}
