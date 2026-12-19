import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { requiredCaptions } from "../testing/requiredMarkers";
import { RecordCopyModal } from "./RecordCopyModal";

/** The dialog behind a change request's Copy row: the code of the requirement the copy is raised against. */
const meta: Meta<typeof RecordCopyModal> = {
  title: "Components/RecordCopyModal",
  component: RecordCopyModal,
  args: { recordLabel: "Change request", targetLabel: "Requirement", onCopy: fn(async () => true), onClose: fn() },
};
export default meta;

type Story = StoryObj<typeof RecordCopyModal>;

const body = () => within(document.body);

/** No field is required: an empty code keeps the original's requirement. */
export const OpenWithNothingRequired: Story = {
  play: async () => {
    const dialog = within(await body().findByRole("dialog", { name: "Copy change request" }));
    await expect(requiredCaptions(document.body)).toEqual([]);
    await expect(dialog.getByRole("textbox", { name: "Requirement" })).toHaveValue("");
    await expect(dialog.getByRole("button", { name: "Copy" })).toBeEnabled();
  },
};

export const CopiesWithTheTypedCodeAndCloses: Story = {
  play: async ({ args }) => {
    const dialog = within(await body().findByRole("dialog", { name: "Copy change request" }));
    await userEvent.type(dialog.getByRole("textbox", { name: "Requirement" }), " REQ-004 ");
    await userEvent.click(dialog.getByRole("button", { name: "Copy" }));
    await waitFor(() => expect(args.onCopy).toHaveBeenCalledWith("REQ-004"));
    await waitFor(() => expect(args.onClose).toHaveBeenCalled());
  },
};

/** A refused copy (already reported by the caller) leaves the dialog open with what was typed. */
export const ARefusedCopyKeepsTheDialogOpen: Story = {
  args: { onCopy: fn(async () => false) },
  play: async ({ args }) => {
    const dialog = within(await body().findByRole("dialog", { name: "Copy change request" }));
    await userEvent.type(dialog.getByRole("textbox", { name: "Requirement" }), "NOPE-1");
    await userEvent.click(dialog.getByRole("button", { name: "Copy" }));
    await waitFor(() => expect(args.onCopy).toHaveBeenCalledWith("NOPE-1"));
    await expect(args.onClose).not.toHaveBeenCalled();
    await expect(dialog.getByRole("textbox", { name: "Requirement" })).toHaveValue("NOPE-1");
  },
};
