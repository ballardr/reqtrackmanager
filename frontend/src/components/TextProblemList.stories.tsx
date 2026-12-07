import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { TextProblemList } from "./TextProblemList";

const meta: Meta<typeof TextProblemList> = {
  title: "Components/TextProblemList",
  component: TextProblemList,
};
export default meta;

type Story = StoryObj<typeof TextProblemList>;

/** Each row says its line and column; a row that can jump reports its line when chosen. */
export const RowsNameTheirLineAndColumnAndJump: Story = {
  args: {
    problems: [
      { line: 3, column: 5, message: "Unknown element type." },
      { line: 7, column: null, message: "A name is required." },
      { line: 0, column: null, message: "The text starts with no header." },
    ],
    onJump: fn(),
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("3 problems to fix")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Line 3, column 5: Unknown element type." }));
    await expect(args.onJump).toHaveBeenCalledWith(3);
    await expect(canvas.getByRole("button", { name: "Line 7: A name is required." })).toBeInTheDocument();
    // A problem about the whole text has no line to jump to.
    await expect(canvas.getByText("The text starts with no header.")).toBeInTheDocument();
    await expect(canvas.getAllByRole("button")).toHaveLength(2);
  },
};

/** Without a jump handler the rows are plain text; an empty list draws nothing. */
export const RowsAreTextWithoutAJumpHandler: Story = {
  args: { problems: [{ line: 2, column: 1, message: "Bad." }], title: "1 warning" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("1 warning")).toBeInTheDocument();
    await expect(canvas.getByText("Line 2, column 1: Bad.")).toBeInTheDocument();
    await expect(canvas.queryByRole("button")).toBeNull();
  },
};

export const NothingForAnEmptyList: Story = {
  args: { problems: [] },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.textContent).toBe("");
  },
};
