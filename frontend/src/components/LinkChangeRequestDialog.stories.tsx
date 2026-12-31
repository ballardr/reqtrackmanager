import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { requiredCaptions } from "../testing/requiredMarkers";
import { STRESS_TEXT } from "../testing/stressFixtures";
import { LinkChangeRequestDialog } from "./LinkChangeRequestDialog";

/**
 * The dialog of Request removal and Request confirmation on a link row: the one required reason. The dialog sends
 * nothing itself.
 */
const meta: Meta<typeof LinkChangeRequestDialog> = {
  title: "Components/LinkChangeRequestDialog",
  component: LinkChangeRequestDialog,
  args: { action: "remove", onClose: fn(), onSubmit: fn(async () => undefined) },
};
export default meta;

type Story = StoryObj<typeof LinkChangeRequestDialog>;

/** Sending needs a reason, and the trimmed reason is handed on. */
export const AReasonIsRequired: Story = {
  play: async ({ args }) => {
    const body = within(document.body);
    const dialog = within(await body.findByRole("dialog", { name: "Request removal of this link" }));
    await expect(requiredCaptions(document.body)).toEqual(["Reason"]);
    await expect(dialog.getByRole("button", { name: "Send request" })).toBeDisabled();
    await userEvent.type(dialog.getByLabelText(/Reason/), "  Created in error  ");
    await userEvent.click(dialog.getByRole("button", { name: "Send request" }));
    await expect(args.onSubmit).toHaveBeenCalledWith("Created in error");
  },
};

export const AskingForConfirmationIsTitledForIt: Story = {
  args: { action: "confirm" },
  play: async () => {
    await expect(await within(document.body).findByRole("dialog", { name: "Request confirmation of this link" })).toBeVisible();
  },
};

export const ReasonIsLimited: Story = {
  play: async () => {
    const dialog = within(await within(document.body).findByRole("dialog"));
    await expect(dialog.getByLabelText(/Reason/)).toHaveAttribute("maxlength", "500");
  },
};

/** An unbroken word stays inside the dialog. */
export const LongText: Story = {
  play: async () => {
    const dialog = await within(document.body).findByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText(/Reason/), STRESS_TEXT.word.repeat(3));
    await expect(dialog.scrollWidth).toBeLessThanOrEqual(dialog.clientWidth);
  },
};
