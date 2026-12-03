/**
 * Module: components/ManagedGroupNotice.stories
 *
 * Stories for the warning shown where a role is granted to a group that has managers: none, one and several
 * managers, and the badge drawn in a table cell.
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";

import { ManagedGroupNotice } from "./ManagedGroupNotice";

const meta: Meta<typeof ManagedGroupNotice> = {
  title: "Components/ManagedGroupNotice",
  component: ManagedGroupNotice,
};
export default meta;

type Story = StoryObj<typeof ManagedGroupNotice>;

/** A group with no managers draws nothing. */
export const NoManagers: Story = {
  args: { count: 0 },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.textContent).toBe("");
  },
};

/** One manager. */
export const OneManager: Story = {
  args: { count: 1 },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByRole("status")).toHaveTextContent("This group has 1 manager who can change its members.");
  },
};

/** Several managers. */
export const SeveralManagers: Story = {
  args: { count: 3 },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByRole("status")).toHaveTextContent("This group has 3 managers who can change its members.");
  },
};

/** In a table cell: a warning badge with the full sentence in its tooltip. */
export const Compact: Story = {
  args: { count: 2, compact: true },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("2 managers")).toBeInTheDocument();
  },
};
