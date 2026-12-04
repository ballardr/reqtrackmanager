import type { Meta, StoryObj } from "@storybook/react-vite";
import { MemoryRouter } from "react-router-dom";
import { expect, fn, userEvent, within } from "storybook/test";

import { BackLink } from "./BackLink";
import { STRESS_TEXT } from "../testing/stressFixtures";

/** The one control that leads back to a list or page: a link reading "← {destination}". */
const meta: Meta<typeof BackLink> = {
  title: "Components/BackLink",
  component: BackLink,
  decorators: [(Story) => <MemoryRouter><div style={{ maxWidth: 320 }}><Story /></div></MemoryRouter>],
};
export default meta;
type Story = StoryObj<typeof BackLink>;

/** The link draws the arrow and names the destination; it leads to the list's address. */
export const ToAList: Story = {
  args: { to: "/projects/project-1/requirements", label: "Requirements" },
  play: async ({ canvasElement }) => {
    const link = within(canvasElement).getByRole("link", { name: "← Requirements" });
    await expect(link).toHaveAttribute("href", "/projects/project-1/requirements");
  },
};

/** A view that switches between its own states uses a button that reads the same. */
export const SwitchingViewsInAPage: Story = {
  args: { onClick: fn(), label: "3 connections" },
  play: async ({ canvasElement, args }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "← 3 connections" }));
    await expect(args.onClick).toHaveBeenCalledTimes(1);
  },
};

/** A long unbroken destination name stays inside its column. */
export const LongText: Story = {
  args: { to: "/standards", label: STRESS_TEXT.name },
  play: async ({ canvasElement }) => {
    const link = within(canvasElement).getByRole("link");
    await expect(link.scrollWidth).toBeLessThanOrEqual(link.parentElement!.clientWidth + 1);
  },
};
