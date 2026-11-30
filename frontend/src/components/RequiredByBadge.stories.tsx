import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, userEvent, within } from "storybook/test";

import { RequiredByBadge } from "./RequiredByBadge";

const meta: Meta<typeof RequiredByBadge> = {
  title: "Components/RequiredByBadge",
  component: RequiredByBadge,
  args: { sources: ["Safety critical", "Regulated"] },
};
export default meta;

type Story = StoryObj<typeof RequiredByBadge>;

/** The tooltip names every profile that requires the group. */
export const NamesWhatRequiresIt: Story = {
  play: async ({ canvasElement }) => {
    const badge = within(canvasElement).getByText("Required");
    await userEvent.tab();
    await expect(badge).toBeInTheDocument();
    await expect(await within(document.body).findByRole("tooltip")).toHaveTextContent("Required by Safety critical, Regulated.");
  },
};

/** A group nothing requires has no badge. */
export const NotRequired: Story = {
  args: { sources: [] },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByText("Required")).toBeNull();
  },
};
