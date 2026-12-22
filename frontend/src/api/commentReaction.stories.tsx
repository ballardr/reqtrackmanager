import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn } from "storybook/test";

import { api } from "./client";
import { setCommentReaction } from "./commentReaction";

/** The request behind a comment's heart: the shared helper is the single place that chooses its direction. */
const meta: Meta = { title: "Utils/commentReaction", render: () => <p>Pure helper; see the interactions.</p> };
export default meta;

type Story = StoryObj;

const URL = "/api/v1/projects/p-1/things/t-1/comments/c-1/reaction";

/** A first click (the viewer had not reacted) adds the heart with a PUT and never removes one. */
export const FirstClickAddsTheHeart: Story = {
  beforeEach: () => {
    spyOn(api, "put").mockResolvedValue(undefined);
    spyOn(api, "delete").mockResolvedValue(undefined);
  },
  play: async () => {
    await setCommentReaction(URL, false);
    await expect(api.put).toHaveBeenCalledWith(URL);
    await expect(api.delete).not.toHaveBeenCalled();
  },
};

/** A click on a heart the viewer already gave removes it with a DELETE and never adds one. */
export const ClickOnAnExistingHeartRemovesIt: Story = {
  beforeEach: () => {
    spyOn(api, "put").mockResolvedValue(undefined);
    spyOn(api, "delete").mockResolvedValue(undefined);
  },
  play: async () => {
    await setCommentReaction(URL, true);
    await expect(api.delete).toHaveBeenCalledWith(URL);
    await expect(api.put).not.toHaveBeenCalled();
  },
};
