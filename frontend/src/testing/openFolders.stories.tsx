/**
 * Stories for the bound on remembered open folders (`hooks/useOpenFolders`), which keeps one preference from filling the
 * size limit every preference shares.
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import { MAX_OPEN_FOLDERS, MAX_REMEMBERED_FOLDERS, rememberFolders } from "../hooks/useOpenFolders";

const meta: Meta = { title: "Testing/Open folders", render: () => <p>The bound on remembered open folders.</p> };
export default meta;

type Story = StoryObj;

const ids = (list: string, count: number) => Array.from({ length: count }, (_, index) => `${list}-${index}`);

export const OldestListsAreForgottenFirst: Story = {
  play: async () => {
    let saved: Record<string, string[]> = {};
    for (const list of ["a", "b", "c"]) saved = rememberFolders(saved, list, ids(list, 80));
    await expect(Object.keys(saved)).toEqual(["b", "c"]);
    // Changing a list makes it the newest, so the other one is forgotten next.
    saved = rememberFolders(saved, "b", ids("b", 90));
    saved = rememberFolders(saved, "d", ids("d", 90));
    await expect(Object.keys(saved)).toEqual(["b", "d"]);
    await expect(Object.values(saved).flat().length).toBeLessThanOrEqual(MAX_REMEMBERED_FOLDERS);
  },
};

export const OneListIsBoundedAndAnEmptyOneDropped: Story = {
  play: async () => {
    const saved = rememberFolders({ other: ["x"] }, "big", ids("big", MAX_OPEN_FOLDERS + 5));
    await expect(saved.big).toHaveLength(MAX_OPEN_FOLDERS);
    await expect(saved.big[0]).toBe("big-5");
    await expect(rememberFolders(saved, "big", [])).toEqual({ other: ["x"] });
  },
};
