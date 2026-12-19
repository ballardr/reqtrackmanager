import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import { saveStatusLine } from "./editorStatus";

const base = { notSaved: null, saving: false, autosave: true, dirty: false, draftKept: true, savedAt: null };

const meta: Meta = { title: "Utils/editorStatus" };
export default meta;

type Story = StoryObj;

/** One order for every editor: what stopped saving, a save under way, unsaved changes, then the last save. */
export const ChoosesTheSentence: Story = {
  render: () => <div>Status sentences</div>,
  play: async () => {
    await expect(saveStatusLine({ ...base, notSaved: "the diagram was changed by someone else", saving: true, dirty: true }))
      .toEqual({ status: "Not saved: the diagram was changed by someone else", problem: true });
    await expect(saveStatusLine({ ...base, saving: true })).toEqual({ status: "Saving…", problem: false });
    await expect(saveStatusLine({ ...base, dirty: true })).toEqual({ status: "Saving…", problem: false });
    await expect(saveStatusLine({ ...base, autosave: false, dirty: true }))
      .toEqual({ status: "Unsaved changes kept in this browser", problem: false });
    await expect(saveStatusLine({ ...base, autosave: false, dirty: true, draftKept: false }))
      .toEqual({ status: "Unsaved changes could not be kept in this browser", problem: true });
    await expect(saveStatusLine(base)).toEqual({ status: "No unsaved changes", problem: false });
    await expect(saveStatusLine({ ...base, savedAt: new Date(2026, 11, 19, 14, 5) }).status).toMatch(/^Saved /);
  },
};
