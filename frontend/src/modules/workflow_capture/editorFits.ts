/**
 * Module: modules/workflow_capture/editorFits
 *
 * A story helper: checks that an editor opened on a diagram element keeps its width however long the text in it is.
 * Used by stories only.
 */
import { expect } from "storybook/test";

/** The widest an editor may be: its body's 28rem plus the popover's padding and border. */
const MAX_EDITOR_WIDTH = 28 * 16 + 40;

/**
 * @param dialog The editor's popover.
 * @throws When the popover is wider than an editor may be, or something inside it sticks out of it.
 */
export async function expectEditorFits(dialog: HTMLElement): Promise<void> {
  const box = dialog.getBoundingClientRect();
  await expect(box.width).toBeLessThanOrEqual(MAX_EDITOR_WIDTH);
  await expect(dialog.scrollWidth).toBeLessThanOrEqual(dialog.clientWidth + 1);
  const outside = Array.from(dialog.querySelectorAll<HTMLElement>("input, select, textarea, button, [role=combobox]"))
    .filter((el) => el.getBoundingClientRect().width > 0 && el.getBoundingClientRect().right > box.right + 1);
  await expect(outside.map((el) => el.getAttribute("aria-label") ?? el.textContent)).toEqual([]);
}
