/**
 * Module: testing/filterFields
 *
 * Story and test helper for a list drawn by `FilteredList`: its filter fields are in a side card when the list's box is
 * wide and in the Filters popover when it is not, so a test reaches them through this helper and works in either.
 */
import { userEvent, waitFor, within } from "storybook/test";

/**
 * Opens the Filters popover when the list shows one and returns the queries that find the filter fields.
 *
 * @param canvas The queries of the story's canvas.
 * @returns The page-wide queries while the popover is open, otherwise the canvas's own (the fields are in the side card).
 */
export async function filterFields(canvas: ReturnType<typeof within>): Promise<ReturnType<typeof within>> {
  const button = canvas.queryByRole("button", { name: /^Filters/ });
  if (!button) return canvas;
  if (button.getAttribute("aria-expanded") !== "true") await userEvent.click(button);
  await waitFor(() => within(document.body).getByRole("dialog", { name: "Filters" }));
  return within(document.body);
}
