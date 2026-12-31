import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { ToggleSwitch } from "./ToggleSwitch";

const meta: Meta<typeof ToggleSwitch> = {
  title: "Components/ToggleSwitch",
  component: ToggleSwitch,
  args: { label: "Require 2FA" },
};
export default meta;

type Story = StoryObj<typeof ToggleSwitch>;

export const Off: Story = {
  args: { checked: false, onChange: fn() },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    const toggle = canvas.getByRole("switch");
    await expect(toggle).toHaveAttribute("aria-checked", "false");
    await userEvent.click(toggle);
    await expect(args.onChange).toHaveBeenCalledWith(true);
  },
};

export const On: Story = {
  args: { checked: true, onChange: fn() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("switch")).toHaveAttribute("aria-checked", "true");
  },
};

export const Disabled: Story = {
  args: { checked: false, disabled: true, onChange: fn() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("switch")).toBeDisabled();
  },
};

const REASON = "Kept on by the traceability rules:\n• Verified requirements\n• Tested risks\nAn organisation administrator can change it.";

/** A switch that cannot be changed gives its reason to the pointer, and using it changes nothing. */
export const UnavailableSaysWhyToThePointer: Story = {
  args: { checked: true, unavailableReason: REASON, onChange: fn() },
  play: async ({ canvasElement, args }) => {
    const toggle = within(canvasElement).getByRole("switch", { name: "Require 2FA" });
    await expect(toggle).toHaveAttribute("aria-disabled", "true");
    await userEvent.hover(toggle);
    await expect(await within(document.body).findByRole("tooltip")).toHaveTextContent(/Verified requirements.*Tested risks/);
    await userEvent.click(toggle);
    await userEvent.unhover(toggle);
    // The press keeps the reason open, as a tap does.
    await expect(within(document.body).getByRole("tooltip")).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(within(document.body).queryByRole("tooltip")).not.toBeInTheDocument());
    await expect(args.onChange).not.toHaveBeenCalled();
  },
};

/** The keyboard reaches the switch, hears the reason as its description, and cannot change it. */
export const UnavailableSaysWhyToTheKeyboard: Story = {
  args: { checked: false, unavailableReason: "Turn on the module first.", onChange: fn() },
  play: async ({ canvasElement, args }) => {
    const toggle = within(canvasElement).getByRole("switch", { name: "Require 2FA" });
    await userEvent.tab();
    await expect(toggle).toHaveFocus();
    await expect(toggle).toHaveAccessibleDescription("Turn on the module first.");
    await userEvent.keyboard(" ");
    await userEvent.keyboard("{Enter}");
    await expect(args.onChange).not.toHaveBeenCalled();
    await expect(toggle).toHaveAttribute("aria-checked", "false");
  },
};

/** An empty reason leaves an ordinary switch. */
export const NoReasonIsAnOrdinarySwitch: Story = {
  args: { checked: false, unavailableReason: null, onChange: fn() },
  play: async ({ canvasElement, args }) => {
    await userEvent.click(within(canvasElement).getByRole("switch"));
    await expect(args.onChange).toHaveBeenCalledWith(true);
  },
};

/**
 * PreferencesPage.tsx's 2FA toggle renders this inside a CollapsibleSection title, whose header collapses the section on
 * click; this pins the `stopPropagation` behaviour documented in ToggleSwitch.tsx: clicking the switch never also fires
 * the header's click handler.
 */
function NestedInClickableHeader() {
  const [collapsed, setCollapsed] = useState(false);
  const [checked, setChecked] = useState(false);
  return (
    <div>
      <div
        role="button"
        tabIndex={0}
        onClick={() => setCollapsed((c) => !c)}
        className="row"
        style={{ gap: "var(--space-3)", cursor: "pointer" }}
      >
        <ToggleSwitch checked={checked} onChange={setChecked} label="Enable 2FA" />
        <span>Two-factor authentication ({collapsed ? "collapsed" : "expanded"})</span>
      </div>
    </div>
  );
}

export const NestedInClickableHeaderStory: StoryObj<typeof NestedInClickableHeader> = {
  name: "Nested in clickable header (stopPropagation)",
  render: () => <NestedInClickableHeader />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText(/expanded/)).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("switch"));
    // The section must still read "expanded" — the click toggled only the
    // switch, and never bubbled up to collapse the header.
    await expect(canvas.getByText(/expanded/)).toBeInTheDocument();
    await expect(canvas.getByRole("switch")).toHaveAttribute("aria-checked", "true");
  },
};

export const LightTheme: Story = { args: { checked: true, onChange: fn() }, globals: { theme: "light" } };
export const DarkTheme: Story = { args: { checked: true, onChange: fn() }, globals: { theme: "dark" } };
