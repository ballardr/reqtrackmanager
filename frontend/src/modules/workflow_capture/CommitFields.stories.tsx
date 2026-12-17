import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fn, userEvent, within } from "storybook/test";

import { requiredCaptions } from "../../testing/requiredMarkers";
import { CommitField } from "./CommitFields";

const committed = fn();

/** A field holding its own stored value, as a selection panel's model does, with a change made from elsewhere. */
function Held() {
  const [value, setValue] = useState("Take the order");
  return (
    <div className="stack" style={{ maxWidth: 320 }}>
      <CommitField
        label="Name" required value={value} help="The step's name."
        onCommit={(next) => { committed(next); setValue(next); }}
      />
      <button type="button" className="btn btn-sm" onClick={() => setValue("Take the order")}>Undo</button>
    </div>
  );
}

/** The one-line field of a diagram editor's selection panel, which reports its value once. */
const meta: Meta<typeof Held> = {
  title: "Modules/WorkflowCapture/CommitFields",
  component: Held,
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof Held>;

export const KeepsTheFocusAndFollowsTheValue: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const field = canvas.getByRole("textbox", { name: "Name" });
    await expect(requiredCaptions(canvasElement)).toEqual(["Name"]);
    await userEvent.clear(field);
    await userEvent.type(field, "Pay{Enter}");
    await expect(committed).toHaveBeenLastCalledWith("Pay");
    await expect(field).toHaveFocus();
    // A value changed elsewhere replaces what the same field shows.
    await userEvent.click(canvas.getByRole("button", { name: "Undo" }));
    await expect(field).toHaveValue("Take the order");
    // A required value that is emptied returns to what it was.
    await userEvent.clear(field);
    await userEvent.tab();
    await expect(field).toHaveValue("Take the order");
  },
};
