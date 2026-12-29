/**
 * Module: testing/listTable
 *
 * Shared story assertions for the table of a list page (style guide "Pattern: table ground"): the table stands on the
 * page, and a short value such as a type name or a date is drawn on one line.
 */
import { expect } from "storybook/test";

/**
 * Asserts that at least one table is drawn and that none stands in a card.
 *
 * @param canvasElement The story's canvas element.
 */
export async function expectTableOnPage(canvasElement: HTMLElement): Promise<void> {
  const tables = [...canvasElement.querySelectorAll("table")];
  await expect(tables.length).toBeGreaterThan(0);
  await expect(tables.filter((table) => table.closest(".card"))).toEqual([]);
}

/**
 * Asserts that an element's text is drawn on one line.
 *
 * @param element The element that holds the text.
 */
export async function expectOneLine(element: HTMLElement): Promise<void> {
  const range = document.createRange();
  range.selectNodeContents(element);
  const tops = new Set([...range.getClientRects()].filter((box) => box.width > 0).map((box) => Math.round(box.top)));
  await expect(tops.size, `lines of "${element.textContent}"`).toBe(1);
}
