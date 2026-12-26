/**
 * Module: testing/addRecordType
 *
 * The story step that gives a record type its own row in a per-type policy through "Add record type".
 */
import { userEvent, within } from "storybook/test";

/**
 * Chooses a record type in the "Add record type" dialog and confirms it.
 *
 * @param canvas The queries of the part of the screen holding the policy table's "Add record type" button.
 * @param label The record type's name as the dialog lists it.
 */
export async function addRecordType(canvas: ReturnType<typeof within>, label: string): Promise<void> {
  await userEvent.click(await canvas.findByRole("button", { name: "Add record type" }));
  const dialog = within(await within(document.body).findByRole("dialog", { name: "Add record type" }));
  // The option is passed as an element: a name holding "&" does not match by text alone.
  await userEvent.selectOptions(dialog.getByRole("combobox", { name: /Record type/ }), dialog.getByRole("option", { name: label }));
  await userEvent.click(dialog.getByRole("button", { name: "Add" }));
}
