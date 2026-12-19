import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { keptDraft } from "../testing/draftHelpers";
import { withEditorChoices } from "../testing/storybook-helpers";
import { clearEditorDrafts } from "../utils/editorDrafts";
import { useEditorDraft } from "./useEditorDraft";

const KEY = "story.draft";

function Host() {
  const [text, setText] = useState("");
  const { draftKept } = useEditorDraft({ draftKey: KEY, value: { text }, baseVersion: 3, signature: text, dirty: text !== "" });
  return (
    <div>
      <input aria-label="Text" value={text} onChange={(event) => setText(event.target.value)} />
      <p role="status">{draftKept ? "Draft kept" : "Draft not kept"}</p>
    </div>
  );
}

const meta: Meta<typeof Host> = {
  title: "Hooks/useEditorDraft",
  component: Host,
  decorators: [withEditorChoices(true)],
  beforeEach: () => { clearEditorDrafts(); },
};
export default meta;

type Story = StoryObj<typeof Host>;

/** Unsaved changes are written with the version they were made against, and removed once nothing is unsaved. */
export const KeepsTheDraftWhileUnsaved: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(keptDraft(KEY)).toBeNull();
    await userEvent.type(canvas.getByRole("textbox", { name: "Text" }), "abc");
    await waitFor(() => expect(keptDraft(KEY)).toEqual({ baseVersion: 3, value: { text: "abc" } }));
    await userEvent.clear(canvas.getByRole("textbox", { name: "Text" }));
    await waitFor(() => expect(keptDraft(KEY)).toBeNull());
  },
};

/** When the browser storage refuses the draft the hook says so, so the editor can warn before the tab closes. */
export const SaysWhenTheDraftCouldNotBeKept: Story = {
  beforeEach: () => { spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("full"); }); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.type(canvas.getByRole("textbox", { name: "Text" }), "a");
    await expect(await canvas.findByText("Draft not kept")).toBeInTheDocument();
  },
};
