import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fn, screen, userEvent, within } from "storybook/test";

import { CreatableSelect } from "./CreatableSelect";

const OPTIONS = [
  { value: "a", label: "Customer" },
  { value: "b", label: "Support team" },
];

/** Holds the chosen value and the list, as the form that owns the list does. */
function Harness({
  onCreate, onChange, startValue = "", inline,
}: { onCreate?: (name: string) => void; onChange?: (v: string) => void; startValue?: string; inline?: boolean }) {
  const [value, setValue] = useState(startValue);
  const [options, setOptions] = useState(OPTIONS);
  return (
    <CreatableSelect
      label="Lane" helpNotNeeded inline={inline} value={value} options={options} clearLabel="Continue from the step above"
      onChange={(next) => { setValue(next); onChange?.(next); }}
      onCreate={(name) => {
        onCreate?.(name);
        setOptions((o) => [...o, { value: name, label: name }]);
        setValue(name);
      }}
    />
  );
}

const meta: Meta<typeof Harness> = { title: "Components/CreatableSelect", component: Harness, args: { onChange: fn(), onCreate: fn() } };
export default meta;
type Story = StoryObj<typeof Harness>;

export const ChoosesAnExistingEntry: Story = {
  play: async ({ canvasElement, args }) => {
    const input = within(canvasElement).getByRole("combobox", { name: "Lane" });
    await userEvent.click(input);
    await userEvent.click(await screen.findByRole("option", { name: "Support team" }));
    await expect(args.onChange).toHaveBeenCalledWith("b");
    await expect(input).toHaveValue("Support team");
  },
};

export const CreatesATypedName: Story = {
  play: async ({ canvasElement, args }) => {
    const input = within(canvasElement).getByRole("combobox", { name: "Lane" });
    await userEvent.type(input, "Finance");
    await userEvent.click(await screen.findByRole("option", { name: 'Create "Finance"' }));
    await expect(args.onCreate).toHaveBeenCalledWith("Finance");
    await expect(input).toHaveValue("Finance");
  },
};

export const ATypedNameThatMatchesChoosesTheEntry: Story = {
  play: async ({ canvasElement, args }) => {
    const input = within(canvasElement).getByRole("combobox", { name: "Lane" });
    await userEvent.type(input, "customer{Enter}");
    await expect(args.onCreate).not.toHaveBeenCalled();
    await expect(args.onChange).toHaveBeenCalledWith("a");
  },
};

export const ClearsTheChoice: Story = {
  args: { startValue: "a" },
  play: async ({ canvasElement, args }) => {
    const input = within(canvasElement).getByRole("combobox", { name: "Lane" });
    await userEvent.click(input);
    await userEvent.click(await screen.findByRole("option", { name: "Continue from the step above" }));
    await expect(args.onChange).toHaveBeenCalledWith("");
  },
};

export const KeyboardChoosesTheHighlightedEntry: Story = {
  play: async ({ canvasElement, args }) => {
    const input = within(canvasElement).getByRole("combobox", { name: "Lane" });
    await userEvent.click(input);
    await userEvent.keyboard("{ArrowDown}{ArrowDown}{Enter}");
    await expect(args.onChange).toHaveBeenCalledWith("b");
  },
};

export const InlineHasNoVisibleCaption: Story = {
  args: { inline: true },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    const input = canvas.getByRole("combobox", { name: "Lane" });
    await expect(canvasElement.querySelector("label")).toBeNull();
    await userEvent.click(input);
    await userEvent.click(await screen.findByRole("option", { name: "Customer" }));
    await expect(args.onChange).toHaveBeenCalledWith("a");
  },
};
