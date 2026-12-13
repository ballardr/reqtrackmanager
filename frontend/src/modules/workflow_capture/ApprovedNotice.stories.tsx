import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { ApprovedNotice } from "./ApprovedNotice";

/** The line an Approved workflow's page draws: read-only, with Start revision as the one way to change it. */
const meta: Meta<typeof ApprovedNotice> = {
  title: "Modules/WorkflowCapture/ApprovedNotice",
  component: ApprovedNotice,
  parameters: { a11y: { test: "error" } },
};
export default meta;
type Story = StoryObj<typeof ApprovedNotice>;

/** A person who may change the workflow starts a revision from the notice. */
export const WithAction: Story = {
  args: { onStartRevision: fn() },
  play: async ({ args, canvasElement }) => {
    const notice = within(canvasElement).getByRole("note", { name: "Approved workflow" });
    await expect(notice).toHaveTextContent("approved and read-only");
    await userEvent.click(within(notice).getByRole("button", { name: "Start revision" }));
    await expect(args.onStartRevision).toHaveBeenCalledTimes(1);
  },
};

/** A reader who may not change the workflow sees the sentence only. */
export const ForAReader: Story = {
  play: async ({ canvasElement }) => {
    const notice = within(canvasElement).getByRole("note", { name: "Approved workflow" });
    await expect(within(notice).queryByRole("button")).not.toBeInTheDocument();
  },
};
