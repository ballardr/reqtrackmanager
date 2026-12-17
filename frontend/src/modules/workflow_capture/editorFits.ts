/**
 * Module: modules/workflow_capture/editorFits
 *
 * A story helper: checks that the dialog opened on a diagram element keeps its width and its header however long the text
 * in it is. Used by stories only.
 */
import { expect } from "storybook/test";

/** The widest the element dialog may be: the shared dialog's large size. */
const MAX_EDITOR_WIDTH = 900;

/**
 * @param dialog The element dialog.
 * @throws When the dialog is wider than allowed or than the window, its header or body scrolls sideways, or a control sticks out of its body.
 */
export async function expectEditorFits(dialog: HTMLElement): Promise<void> {
  const box = dialog.getBoundingClientRect();
  await expect(box.width).toBeLessThanOrEqual(MAX_EDITOR_WIDTH);
  await expect(box.left).toBeGreaterThanOrEqual(0);
  await expect(box.right).toBeLessThanOrEqual(window.innerWidth + 1);
  const header = dialog.querySelector<HTMLElement>(".dialog-header");
  if (header) await expect(header.scrollWidth).toBeLessThanOrEqual(header.clientWidth + 1);
  const content = dialog.querySelector<HTMLElement>(".dialog-body") ?? dialog;
  await expect(content.scrollWidth).toBeLessThanOrEqual(content.clientWidth + 1);
  const right = content.getBoundingClientRect().right;
  const outside = Array.from(content.querySelectorAll<HTMLElement>("input, select, textarea, button, [role=combobox]"))
    .filter((el) => el.getBoundingClientRect().width > 0 && el.getBoundingClientRect().right > right + 1);
  await expect(outside.map((el) => el.getAttribute("aria-label") ?? el.textContent)).toEqual([]);
}
