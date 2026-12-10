/**
 * Module: components/treeGuides.stories
 *
 * The guide lines a tree row draws, read from the depths of the visible rows.
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import { treeGuides } from "./treeGuides";

const meta: Meta = { title: "Components/TreeGuides" };
export default meta;

export const EndsALevelAtItsLastChildAndNotAmongItsGrandchildren: StoryObj = {
  render: () => <p>Guide states from row depths.</p>,
  play: async () => {
    // A (0), B (1), C (2), D (1), E (2), F (0): level 1 runs A to D, so E (under D) draws none; each level 2 line is one row.
    await expect(treeGuides([0, 1, 2, 1, 2, 0])).toEqual([
      [], ["through"], ["through", "end"], ["end"], ["none", "end"], [],
    ]);
  },
};

export const AGrandchildOfTheLastChildDrawsOnlyItsOwnLevel: StoryObj = {
  render: () => <p>Guide states from row depths.</p>,
  play: async () => {
    // The last child (row 1) ends level 1 at its own elbow, so its child (row 2) draws no level 1 line.
    await expect(treeGuides([0, 1, 2])).toEqual([[], ["end"], ["none", "end"]]);
    await expect(treeGuides([])).toEqual([]);
    await expect(treeGuides([0, 0])).toEqual([[], []]);
  },
};
