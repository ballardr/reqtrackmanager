import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { EditorConflictNotice } from "./EditorConflictNotice";

const meta: Meta<typeof EditorConflictNotice> = {
  title: "Components/EditorConflictNotice",
  component: EditorConflictNotice,
  args: { record: "diagram", onReload: fn() },
};
export default meta;

type Story = StoryObj<typeof EditorConflictNotice>;

/** The notice names the record and offers one Reload that names it too. */
export const ReloadsTheRecord: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("status")).toHaveTextContent("This diagram was changed by someone else.");
    await userEvent.click(canvas.getByRole("button", { name: "Reload diagram" }));
    await expect(args.onReload).toHaveBeenCalledTimes(1);
  },
};
