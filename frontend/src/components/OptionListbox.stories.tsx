import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fn, userEvent, within } from "storybook/test";

import { OptionListbox, type OptionGroup } from "./OptionListbox";

const FIRST: OptionGroup[] = [{
  options: [
    { key: "task", label: "Task", description: "Work of no particular kind." },
    { key: "user_task", label: "User task", description: "Work a person does through a form or screen." },
  ],
}];
const MORE: OptionGroup[] = [
  { heading: "Activities", options: [{ key: "manual_task", label: "Manual task", description: "Work a person does without a system." }] },
  { heading: "Gateways", options: [{ key: "inclusive_gateway", label: "Inclusive gateway", description: "One or more paths are taken." }] },
];

/** A listbox with the state a picker gives it, so the second level opens and a choice shows. */
function Harness({ onChoose, startOpen = false, value = "task" }: { onChoose: (key: string) => void; startOpen?: boolean; value?: string | null }) {
  const [expanded, setExpanded] = useState(startOpen);
  return (
    <div style={{ width: 360 }}>
      <OptionListbox
        ariaLabel="Types" groups={FIRST} value={value} onChoose={onChoose}
        more={{ label: "More types", expanded, onToggle: () => setExpanded((now) => !now), groups: MORE }}
      />
    </div>
  );
}

/** The one list of choices a picker opens: text rows with a meaning, groups and a second level. */
const meta: Meta<typeof Harness> = {
  title: "Components/OptionListbox",
  component: Harness,
  args: { onChoose: fn() },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof Harness>;

/** Each row states its meaning in its accessible name and the chosen one is selected; the second level starts closed. */
export const RowsNameTheirMeaning: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("option", { name: /^Task.*Work of no particular kind/ })).toHaveAttribute("aria-selected", "true");
    await expect(canvas.getByRole("option", { name: /^User task/ })).toHaveAttribute("aria-selected", "false");
    await expect(canvas.queryByRole("option", { name: /^Manual task/ })).not.toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "More types" })).toHaveAttribute("aria-expanded", "false");
  },
};

/** The More row discloses the rows of the next level under their headings and never chooses. */
export const TheMoreRowShowsTheNextLevel: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "More types" }));
    await expect(canvas.getByRole("button", { name: "More types" })).toHaveAttribute("aria-expanded", "true");
    await expect(canvas.getByText("Activities")).toBeInTheDocument();
    await expect(canvas.getByRole("option", { name: /^Inclusive gateway/ })).toBeInTheDocument();
    await expect(args.onChoose).not.toHaveBeenCalled();
  },
};

/** A click on a row reports its key. */
export const AClickChooses: Story = {
  args: { startOpen: true },
  play: async ({ canvasElement, args }) => {
    await userEvent.click(within(canvasElement).getByRole("option", { name: /^Manual task/ }));
    await expect(args.onChoose).toHaveBeenCalledWith("manual_task");
  },
};

/** Down, Home, End move between the visible rows with one row in the Tab order, and Enter chooses. */
export const KeysMoveAndChoose: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    const chosen = canvas.getByRole("option", { name: /^Task/ });
    await expect(chosen).toHaveAttribute("tabindex", "0");
    await expect(canvas.getByRole("option", { name: /^User task/ })).toHaveAttribute("tabindex", "-1");
    chosen.focus();
    await userEvent.keyboard("{ArrowDown}");
    await expect(canvas.getByRole("option", { name: /^User task/ })).toHaveFocus();
    await userEvent.keyboard("{ArrowDown}");
    await expect(canvas.getByRole("button", { name: "More types" })).toHaveFocus();
    await userEvent.keyboard("{Home}");
    await expect(canvas.getByRole("option", { name: /^Task/ })).toHaveFocus();
    await userEvent.keyboard("{End}");
    await expect(canvas.getByRole("button", { name: "More types" })).toHaveFocus();
    await userEvent.keyboard("{ArrowUp}{Enter}");
    await expect(args.onChoose).toHaveBeenCalledWith("user_task");
  },
};
