import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState, type ComponentProps } from "react";
import { expect, userEvent, within } from "storybook/test";

import { expectStressStable, STRESS_TEXT } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { RadioGroupField } from "./RadioGroupField";

/** Holds the choice, as a form does. */
function Held(props: ComponentProps<typeof RadioGroupField<string>>) {
  const [value, setValue] = useState(props.value);
  return <RadioGroupField {...props} value={value} onChange={setValue} />;
}

const meta: Meta<typeof Held> = {
  title: "Components/RadioGroupField",
  component: Held,
  args: {
    label: "Level", helpNotNeeded: true, value: "warning",
    options: [
      { value: "note", label: "Note", description: "Counted in health." },
      { value: "warning", label: "Warning", description: "Counted and highlighted." },
    ],
  },
};
export default meta;

type Story = StoryObj<typeof Held>;

/** Each radio is named by its label and described by the line under it. */
export const NamesAndDescribesEachChoice: Story = {
  play: async ({ canvasElement }) => {
    const note = within(canvasElement).getByRole("radio", { name: "Note" });
    await expect(note).toHaveAccessibleDescription("Counted in health.");
    await userEvent.click(note);
    await expect(note).toBeChecked();
  },
};

export const LongText: Story = {
  render: (args) => (
    <TextStress
      render={(long) => (
        <Held {...args} options={[{ value: "warning", label: long ? STRESS_TEXT.name : "Short", description: long ? STRESS_TEXT.word : "Short." }]} />
      )}
    />
  ),
  play: async ({ canvasElement }) => expectStressStable(canvasElement),
};

export const DarkTheme: Story = { ...NamesAndDescribesEachChoice, globals: { theme: "dark" } };
