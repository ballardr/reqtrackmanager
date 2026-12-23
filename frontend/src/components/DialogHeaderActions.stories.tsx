import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { DialogHeaderActions } from "./DialogHeaderActions";
import { Modal } from "./Modal";

const meta: Meta<typeof DialogHeaderActions> = { title: "Components/DialogHeaderActions", component: DialogHeaderActions };
export default meta;

type Story = StoryObj<typeof DialogHeaderActions>;

/** In a dialog the control is drawn in the pinned header, beside a body far taller than the window, and the reason stays in the body. */
export const InADialogTheControlIsInTheHeader: Story = {
  render: () => (
    <Modal title="Download" onClose={fn()}>
      {Array.from({ length: 60 }, (_, i) => <p key={i}>Parameter {i + 1}</p>)}
      <DialogHeaderActions trailing={<span>Choose a project first.</span>}>
        <button className="btn btn-primary" onClick={fn()}>Download</button>
      </DialogHeaderActions>
    </Modal>
  ),
  play: async () => {
    const dialog = within(within(document.body).getByRole("dialog"));
    const button = dialog.getByRole("button", { name: "Download" });
    await expect(button.closest(".dialog-header-actions")).not.toBeNull();
    await expect(dialog.getByText("Choose a project first.").closest(".dialog-body")).not.toBeNull();
    // Opening the dialog changes nothing a person typed, so Close needs no confirmation.
    await userEvent.keyboard("{Escape}");
  },
};

/** Outside a dialog the control and its reason sit in one row. */
export const OutsideADialogTheControlSitsInARow: Story = {
  render: () => (
    <DialogHeaderActions trailing={<span>Choose a project first.</span>}>
      <button className="btn btn-primary">Download</button>
    </DialogHeaderActions>
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("button", { name: "Download" }).parentElement).toBe(canvas.getByText("Choose a project first.").parentElement);
  },
};
