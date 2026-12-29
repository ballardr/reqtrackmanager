/**
 * Module: testing/listTitle
 *
 * The check that a record list stays readable on an ordinary desktop window: the name column keeps its floor width and a
 * long name does not make its row tall, whatever the other columns hold (docs/ux-style-guide.md, "Pattern: name column of a
 * list page").
 */
import { expect } from "storybook/test";

/** The width a page's content has in a 1440px window beside the navigation menu. */
export const DESKTOP_CONTENT_WIDTH = 1180;

/** The floor of the name column, 16rem. */
const NAME_FLOOR_PX = 256;
/** The most lines a name of about 100 characters takes. */
const MAX_LINES = 4;

const LONG_NAME = "Loss of the primary supply feed during commissioning delays the integration campaign by weeks";

/**
 * Gives every row a long name and measures the table.
 *
 * @param table The list's table, drawn inside a `ListPageLayout` in a box of `DESKTOP_CONTENT_WIDTH`.
 * @param heading The name column's heading.
 */
export async function expectNameReadable(table: HTMLElement, heading: string): Promise<void> {
  const headings = [...table.querySelectorAll<HTMLElement>("thead th")];
  const index = headings.findIndex((th) => th.textContent?.trim() === heading);
  await expect(index).toBeGreaterThanOrEqual(0);
  const names = [...table.querySelectorAll<HTMLTableRowElement>("tbody tr")].map((row) => row.cells[index]);
  const shortened: [Text, string | null][] = [];
  for (const cell of names) {
    const text = document.createTreeWalker(cell, NodeFilter.SHOW_TEXT).nextNode() as Text;
    shortened.push([text, text.textContent]);
    text.textContent = LONG_NAME;
  }
  try {
    await expect(headings[index].getBoundingClientRect().width).toBeGreaterThanOrEqual(NAME_FLOOR_PX);
    for (const [text] of shortened) {
      const range = document.createRange();
      range.selectNodeContents(text);
      const lines = new Set([...range.getClientRects()].map((rect) => Math.round(rect.top))).size;
      await expect(lines).toBeLessThanOrEqual(MAX_LINES);
    }
  } finally {
    for (const [text, original] of shortened) text.textContent = original;
  }
}
