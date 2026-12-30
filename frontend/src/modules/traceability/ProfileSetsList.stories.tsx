import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { ProfileSetsList } from "./ProfileSetsList";

const meta: Meta<typeof ProfileSetsList> = {
  title: "Modules/Governance/ProfileSetsList",
  component: ProfileSetsList,
  args: {
    contributions: [{ key: "traceability:traceability_rules", name: "Traceability rules", count: 3 }],
    offered: new Set(["rules", "configuration", "approval"]),
    onOpen: fn(),
  },
};
export default meta;

type Story = StoryObj<typeof ProfileSetsList>;

/** Each offered part says how much it holds and opens its section, asking for a dialog where it has one. */
export const OffersTheSwitchedOnParts: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("3 set")).toBeInTheDocument();
    await expect(canvas.queryByText("Required groups")).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Add a rule for a record type" }));
    await expect(args.onOpen).toHaveBeenCalledWith("rules", "rule");
    await userEvent.click(canvas.getByRole("button", { name: "Add requirement" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Require a module" }));
    await expect(args.onOpen).toHaveBeenCalledWith("configuration", "module");
  },
};

export const DarkTheme: Story = { ...OffersTheSwitchedOnParts, globals: { theme: "dark" } };
