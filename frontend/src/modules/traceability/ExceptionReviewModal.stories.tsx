import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { ExceptionReviewModal } from "./ExceptionReviewModal";

const meta: Meta<typeof ExceptionReviewModal> = {
  title: "Modules/Traceability/ExceptionReviewModal",
  component: ExceptionReviewModal,
  args: { current: null, onSave: fn(async () => undefined), onClose: fn() },
};
export default meta;

type Story = StoryObj<typeof ExceptionReviewModal>;

/** A review with no next date ends the schedule. */
export const RecordsAReview: Story = {
  play: async ({ args }) => {
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Record a review" }));
    await userEvent.click(dialog.getByRole("button", { name: "Record review" }));
    await waitFor(() => expect(args.onSave).toHaveBeenCalledWith(null, ""));
  },
};
