import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../../api/client";
import { buildUser, withAuth, withRouter, withToast } from "../../../testing/storybook-helpers";
import { CreateComparisonDialog } from "./CreateComparisonDialog";
import { buildComparison, mockComparisonReads, PROJECT_ID } from "./fixtures";

const meta: Meta<typeof CreateComparisonDialog> = {
  title: "Modules/Decisions/Comparisons/CreateComparisonDialog",
  component: CreateComparisonDialog,
  args: { projectId: PROJECT_ID, onCreated: fn(), onCancel: fn() },
  decorators: [withAuth(buildUser({ id: "user-1", display_name: "Alex Morgan" })), withToast(), withRouter("/")],
};
export default meta;

type Story = StoryObj<typeof CreateComparisonDialog>;

/** The new comparison is reported to the panel that links it. */
export const ReportsTheNewComparison: Story = {
  beforeEach: () => {
    mockComparisonReads();
    spyOn(api, "post").mockResolvedValue(buildComparison());
  },
  play: async ({ args }) => {
    const dialog = within(await screen.findByRole("dialog", { name: "New comparison" }));
    await userEvent.type(dialog.getByRole("textbox", { name: "Title" }), "Choose a broker");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(args.onCreated).toHaveBeenCalledWith("comparison-1"));
  },
};
