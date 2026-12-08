import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { AutoSaveStatus } from "./AutoSaveStatus";

/** The status line and Auto-save switch of an editor that saves automatically. */
const meta: Meta<typeof AutoSaveStatus> = {
  title: "Components/AutoSaveStatus",
  component: AutoSaveStatus,
  args: {
    statusLabel: "Save status", status: "No unsaved changes", autosave: true, onAutosave: fn(),
    toggleLabel: "Auto-save", help: "On: changes are saved when editing pauses.\nOff: changes are saved by Save.",
  },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof AutoSaveStatus>;

export const Saving: Story = {
  args: { status: "Saving…" },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("status", { name: "Save status" })).toHaveTextContent("Saving…");
    await userEvent.click(canvas.getByRole("switch", { name: "Auto-save" }));
    await expect(args.onAutosave).toHaveBeenCalledWith(false);
  },
};

export const NotSaved: Story = {
  args: {
    status: "Not saved: the diagram was changed by someone else", problem: true, autosave: false,
    children: <button type="button" className="btn btn-sm">Discard changes</button>,
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("switch", { name: "Auto-save" })).not.toBeChecked();
    await expect(canvas.getByRole("button", { name: "Discard changes" })).toBeInTheDocument();
  },
};
