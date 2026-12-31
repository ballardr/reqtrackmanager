/**
 * Module: testing/rowMenu
 *
 * Story helper for a table row's actions menu: opens the kebab named for its row and chooses an entry, so a story names
 * what it does (`chooseRowMenuItem(canvas, "Actions for Risk", "Exempt a project")`) and not how the menu is built.
 */
import { userEvent, within } from "storybook/test";

/**
 * Opens a row's menu and returns it for queries; a menu that is already open is returned as it is.
 *
 * @param canvas The story's canvas (the menu's trigger is inside it).
 * @param trigger The kebab's accessible name, which names the row ("Actions for Risk").
 */
export async function openRowMenu(canvas: ReturnType<typeof within>, trigger: string): Promise<ReturnType<typeof within>> {
  const open = within(document.body).queryByRole("dialog", { name: trigger });
  if (open) return within(open);
  await userEvent.click(await canvas.findByRole("button", { name: trigger }));
  return within(await within(document.body).findByRole("dialog", { name: trigger }));
}

/**
 * Opens a row's menu and clicks one entry, expanding a parent row first when the entry sits under one.
 *
 * @param canvas The story's canvas.
 * @param trigger The kebab's accessible name.
 * @param item The entry's accessible name.
 * @param parent The parent row that holds the entry, if any ("Remove an exemption").
 */
export async function chooseRowMenuItem(canvas: ReturnType<typeof within>, trigger: string, item: string, parent?: string): Promise<void> {
  const menu = await openRowMenu(canvas, trigger);
  if (parent) {
    const row = menu.getByRole("menuitem", { name: parent });
    if (row.getAttribute("aria-expanded") !== "true") await userEvent.click(row);
  }
  await userEvent.click(await menu.findByRole("menuitem", { name: item }));
}
