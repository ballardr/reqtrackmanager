import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState, type ComponentProps } from "react";
import { expect, userEvent, within } from "storybook/test";

import { parseWorkLimit } from "../utils/workLimit";
import { WorkLimitField } from "./WorkLimitField";

function Controlled(args: ComponentProps<typeof WorkLimitField>) {
  const [value, setValue] = useState(args.value);
  return <WorkLimitField {...args} value={value} onChange={setValue} />;
}

const meta: Meta<typeof WorkLimitField> = {
  title: "Components/WorkLimitField",
  component: WorkLimitField,
  args: { label: "Large operations at once", help: "How many may run.", placeholder: "Server default (2)", value: "" },
  render: (args) => <Controlled {...args} />,
};
export default meta;

type Story = StoryObj<typeof WorkLimitField>;

/** The placeholder says what an empty field means; only whole numbers from 1 to 1,000 are accepted when it is read. */
export const TypeALimit: Story = {
  play: async ({ canvasElement }) => {
    const field = within(canvasElement).getByRole("spinbutton", { name: "Large operations at once" });
    await expect(field).toHaveAttribute("placeholder", "Server default (2)");
    await userEvent.type(field, "3");
    await expect(field).toHaveValue(3);
    await expect(["", " ", "3", "0", "1.5", "1001", "x"].map(parseWorkLimit)).toEqual([null, null, 3, undefined, undefined, undefined, undefined]);
  },
};

/** A read-only field cannot be changed. */
export const Disabled: Story = {
  args: { value: "4", disabled: true },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByRole("spinbutton")).toBeDisabled();
  },
};
