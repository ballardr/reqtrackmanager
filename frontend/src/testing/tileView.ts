/**
 * Module: testing/tileView
 *
 * The check every record list's story makes of its tile view: the toggle draws the rows of the table as tiles, no tile
 * is wider than its track, and the toggle returns to the table.
 */
import { expect, userEvent, waitFor, within } from "storybook/test";

/**
 * Switches a page's list to tiles, compares them with the table and switches back (the choice is remembered, so a story
 * that left it on tiles would change the next one).
 *
 * @param canvasElement The story's root.
 * @param name The list's accessible name.
 */
export async function expectTilesShowTheRows(canvasElement: HTMLElement, name: string | RegExp): Promise<void> {
  const canvas = within(canvasElement);
  const table = await canvas.findByRole("table", { name });
  await waitFor(() => expect(table.querySelectorAll("tbody tr").length).toBeGreaterThan(0));
  const words = table.textContent ?? "";
  const rows = table.querySelectorAll("tbody tr").length;
  await userEvent.click(canvas.getByRole("button", { name: "Tile view" }));
  const tiles = await canvas.findByRole("group", { name });
  await expect(canvas.queryByRole("table", { name })).not.toBeInTheDocument();
  const titles = [...tiles.querySelectorAll(".tile-card-title")];
  await expect(titles).toHaveLength(rows);
  for (const title of titles) await expect(words).toContain(title.textContent?.trim());
  await expect(tiles.scrollWidth).toBeLessThanOrEqual(tiles.clientWidth);
  await userEvent.click(canvas.getByRole("button", { name: "List view" }));
  await expect(await canvas.findByRole("table", { name })).toBeInTheDocument();
}
