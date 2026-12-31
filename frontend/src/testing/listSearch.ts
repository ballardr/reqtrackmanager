/**
 * Module: testing/listSearch
 *
 * The story check for a list whose search appears once it is long (`FilteredRows` with `searchAbove`): a short list draws no
 * search box, and a search leaves only the rows that match.
 * Responsibilities: `expectSearchNarrows` and `expectNoSearch`.
 * Dependencies: `storybook/test`.
 */
import { expect, userEvent, waitFor, within } from "storybook/test";

/**
 * Searches a table and asserts which rows are left.
 *
 * @param root The element that holds the list.
 * @param placeholder The search box's placeholder.
 * @param tableName The table's accessible name.
 * @param text What to search for.
 * @param rows The text each remaining data row contains, in order.
 */
export async function expectSearchNarrows(
  root: HTMLElement, placeholder: string, tableName: string | RegExp, text: string, rows: string[],
): Promise<void> {
  const view = within(root);
  const box = await view.findByPlaceholderText(placeholder);
  await userEvent.type(box, text);
  await waitFor(async () => {
    const [, ...found] = within(view.getByRole("table", { name: tableName })).getAllByRole("row");
    await expect(found).toHaveLength(rows.length);
    for (const [index, row] of found.entries()) await expect(row).toHaveTextContent(rows[index]);
  });
}

/**
 * Asserts that a short list draws no search box.
 *
 * @param root The element that holds the list.
 * @param placeholder The placeholder the search box would have.
 */
export async function expectNoSearch(root: HTMLElement, placeholder: string): Promise<void> {
  await expect(within(root).queryByPlaceholderText(placeholder)).not.toBeInTheDocument();
}
