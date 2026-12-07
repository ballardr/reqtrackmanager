/**
 * Module: testing/sortHelpers
 *
 * Story helpers that pin a `DirectoryTable`'s header sort: read what a column shows in row order, click its header and
 * check the order after each click (ascending, then descending). Shared so every list's sort story reads the same way.
 */
import { expect, userEvent, waitFor, within } from "storybook/test";

/** Each column header's own label, top header line first: its text without the controls beside it, such as a `(?)`. */
export function headerLabels(table: HTMLElement): string[] {
  return within(table).getAllByRole("columnheader").map((th) => ((th.querySelector(".th-with-action > :first-child") ?? th).textContent ?? "").trim());
}

/**
 * The text of each record's cell under the column header `header`, in the order the records are shown (hidden
 * accessible-only text left out). Cells that name their header (`headers`, a two-line table) are found by it.
 */
export function columnTexts(table: HTMLElement, header: string): string[] {
  const headers = within(table).getAllByRole("columnheader");
  const index = headerLabels(table).indexOf(header);
  if (index < 0) throw new Error(`No column header "${header}"`);
  const id = headers[index].id;
  const named = id ? Array.from(table.querySelectorAll(`td[headers="${CSS.escape(id)}"]`)) : [];
  if (named.length > 0) return named.map(visibleText);
  return within(table).getAllByRole("row").slice(1).map((row) => visibleText(row.querySelectorAll("td")[index]));
}

/** A cell's text without its visually hidden (`.sr-only`) parts. */
function visibleText(cell: Element | undefined): string {
  if (!cell) return "";
  const copy = cell.cloneNode(true) as Element;
  copy.querySelectorAll(".sr-only").forEach((node) => node.remove());
  return (copy.textContent ?? "").trim();
}

/**
 * Clicks a sortable column's header twice and checks the column's order after each click: ascending, then descending.
 *
 * @param table The rendered `<table>`.
 * @param header The column header's text (also the sort button's name).
 * @param ascending The column's cell texts, top to bottom, after the first click.
 * @param descending The cell texts after the second click; the reverse of `ascending` when omitted.
 */
export async function expectHeaderSorts(table: HTMLElement, header: string, ascending: string[], descending?: string[]): Promise<void> {
  await userEvent.click(within(table).getByRole("button", { name: header }));
  await waitFor(() => expect(columnTexts(table, header)).toEqual(ascending));
  await userEvent.click(within(table).getByRole("button", { name: header }));
  await waitFor(() => expect(columnTexts(table, header)).toEqual(descending ?? [...ascending].reverse()));
}

/**
 * Clicks a text column's header twice and checks the rows come back ordered by that text, ascending then descending,
 * whatever order the rows started in. For a list whose fixture rows are not worth spelling out; the fixture must hold
 * at least two distinct values in the column, and none empty (an empty value sorts last, which this does not model).
 *
 * @param table The rendered `<table>`.
 * @param header The column header's text (also the sort button's name).
 */
export async function expectHeaderOrdersText(table: HTMLElement, header: string): Promise<void> {
  const texts = columnTexts(table, header);
  expect(new Set(texts).size).toBeGreaterThan(1);
  const ascending = [...texts].sort((a, b) => a.localeCompare(b, undefined, { sensitivity: "base", numeric: true }));
  await expectHeaderSorts(table, header, ascending);
}
