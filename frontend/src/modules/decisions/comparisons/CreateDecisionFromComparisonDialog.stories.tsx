import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, userEvent, waitFor, within } from "storybook/test";

import { CreateDecisionFromComparisonDialog } from "./CreateDecisionFromComparisonDialog";
import { buildConcluded, mockComparisonReads, PROJECT_ID } from "./fixtures";

const meta: Meta<typeof CreateDecisionFromComparisonDialog> = {
  title: "Modules/Decisions/Comparisons/CreateDecisionFromComparisonDialog",
  component: CreateDecisionFromComparisonDialog,
  args: { projectId: PROJECT_ID, comparison: buildConcluded(), onCreate: fn(), onCancel: fn() },
  beforeEach: () => mockComparisonReads(),
};
export default meta;

type Story = StoryObj<typeof CreateDecisionFromComparisonDialog>;

export const TitleAndTypeAreFilledIn: Story = {
  play: async ({ args }) => {
    const dialog = within(await screen.findByRole("dialog", { name: "Create a Decision from this comparison" }));
    await expect(dialog.getByRole("textbox", { name: "Decision title" })).toHaveValue("Choose a message broker");
    await waitFor(() => expect(dialog.getByRole("button", { name: "Create Decision" })).toBeEnabled());
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Decision type" }), "Strategy");
    await userEvent.click(dialog.getByRole("button", { name: "Create Decision" }));
    await expect(args.onCreate).toHaveBeenCalledWith({ decision_type_id: "dt-2", title: "Choose a message broker" });
  },
};
