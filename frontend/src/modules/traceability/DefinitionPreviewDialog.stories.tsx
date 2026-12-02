import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { APPROVAL_STOPS } from "./definitionFixtures";
import { DefinitionPreviewDialog } from "./DefinitionPreviewDialog";

const meta: Meta<typeof DefinitionPreviewDialog> = {
  title: "Modules/Traceability/DefinitionPreviewDialog",
  component: DefinitionPreviewDialog,
  args: { preview: APPROVAL_STOPS, onConfirm: fn(), onCancel: fn() },
};
export default meta;

type Story = StoryObj<typeof DefinitionPreviewDialog>;

export const ListsEachProjectsChanges: Story = {
  play: async ({ args }) => {
    const dialog = within(await within(document.body).findByRole("dialog", { name: "What this change does" }));
    await expect(dialog.getByText(/Saving changes 2 projects/)).toBeInTheDocument();
    await expect(dialog.getByText("Depot refit")).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Save change" }));
    await expect(args.onConfirm).toHaveBeenCalled();
  },
};
