import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, within } from "storybook/test";

import { ApiError } from "../api/client";
import type { ApprovalAdvisory } from "../api/artefactLinks";
import { STRESS_TEXT } from "../testing/stressFixtures";
import { ApprovalAdvisories } from "./ApprovalAdvisories";

const advisory = (n: number, text: string): ApprovalAdvisory => ({
  code: "comparison_not_approved", text, record_type: "options_comparison", record_id: `mca-${n}`, project_id: "project-1",
});

const meta: Meta<typeof ApprovalAdvisories> = {
  title: "Components/ApprovalAdvisories",
  component: ApprovalAdvisories,
  args: {
    projectId: "project-1", artefactType: "decision", recordId: "decision-1",
    load: fn(async () => [
      advisory(1, "MCA-001 Which database? is concluded and has not been approved."), advisory(2, "MCA-002 Which region? has not been concluded."),
    ]),
  },
};
export default meta;

type Story = StoryObj<typeof ApprovalAdvisories>;

export const ListsEachAdvisory: Story = {
  play: async ({ canvasElement, args }) => {
    const notice = within(await within(canvasElement).findByRole("status", { name: "Before you approve" }));
    await expect(notice.getAllByRole("listitem")).toHaveLength(2);
    await expect(args.load).toHaveBeenCalledOnce();
    await expect(args.load).toHaveBeenCalledWith("project-1", "decision", "decision-1");
  },
};

/** With nothing to report the dialog shows no notice. */
export const NothingToReport: Story = {
  args: { load: fn(async () => []) },
  play: async ({ canvasElement, args }) => {
    await expect(args.load).toHaveBeenCalledOnce();
    await expect(within(canvasElement).queryByRole("status")).not.toBeInTheDocument();
  },
};

/** A failed read is stated, so silence always means that there is nothing to report. */
export const LoadFailed: Story = {
  args: { load: fn(async () => { throw new ApiError(500, "Unavailable"); }) },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("The linked records could not be checked. You can still approve.")).toBeVisible();
  },
};

/** Long and unbroken titles wrap inside the notice. */
export const LongText: Story = {
  args: { load: fn(async () => [advisory(1, `${STRESS_TEXT.name} has not been concluded.`), advisory(2, `MCA-002 ${"x".repeat(300)}`)]) },
  render: (args) => <div style={{ width: 360 }}><ApprovalAdvisories {...args} /></div>,
  play: async ({ canvasElement }) => {
    const notice = await within(canvasElement).findByRole("status", { name: "Before you approve" });
    await expect(notice.getBoundingClientRect().width).toBeLessThanOrEqual(360);
    await expect(notice.scrollWidth).toBeLessThanOrEqual(notice.clientWidth);
  },
};
