import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";

import { withRouter } from "../testing/storybook-helpers";
import { LinkedRecordsCell } from "./LinkedRecordsCell";

const meta: Meta<typeof LinkedRecordsCell> = {
  title: "Components/LinkedRecordsCell",
  component: LinkedRecordsCell,
  args: { projectId: "p-1", label: "Derives from" },
  decorators: [withRouter("/")],
};
export default meta;

type Story = StoryObj<typeof LinkedRecordsCell>;

/** Each record links to its page; records the viewer may not be shown are counted. */
export const LinksAndCountsHidden: Story = {
  args: { cell: { references: [{ artefact_type: "requirement", record_id: "req-9", text: "REQ-009", project_id: null }], hidden: 2 } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("link", { name: "REQ-009" })).toHaveAttribute("href", "/projects/p-1/requirements/req-9");
    await expect(canvas.getByText("+2 not shown")).toBeInTheDocument();
  },
};

export const Empty: Story = {
  args: { cell: undefined },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("—")).toBeInTheDocument();
  },
};
