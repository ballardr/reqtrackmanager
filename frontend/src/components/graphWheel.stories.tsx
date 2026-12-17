import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import { sidewaysPan, type WheelLike } from "./graphWheel";

function Host() {
  return <p>Runs the canvas's wheel rule over its cases.</p>;
}

const meta: Meta<typeof Host> = { title: "Components/GraphWheel", component: Host };
export default meta;

type Story = StoryObj<typeof Host>;

const base: WheelLike = { deltaX: 0, deltaY: 0, deltaMode: 0, ctrlKey: false, metaKey: false };

/** A mostly sideways swipe pans by its horizontal distance, in either direction. */
export const ASidewaysSwipePans: Story = {
  play: async () => {
    await expect(sidewaysPan({ ...base, deltaX: 40, deltaY: 5 })).toBe(40);
    await expect(sidewaysPan({ ...base, deltaX: -12 })).toBe(-12);
  },
};

/** A vertical, diagonal, still or pinching event is not a pan, so the canvas keeps its zoom. */
export const OtherEventsAreNotAPan: Story = {
  play: async () => {
    await expect(sidewaysPan({ ...base, deltaY: 40 })).toBeNull();
    await expect(sidewaysPan({ ...base, deltaX: 10, deltaY: 10 })).toBeNull();
    await expect(sidewaysPan({ ...base, deltaX: 10, deltaY: 30 })).toBeNull();
    await expect(sidewaysPan(base)).toBeNull();
    await expect(sidewaysPan({ ...base, deltaX: 40, ctrlKey: true })).toBeNull();
    await expect(sidewaysPan({ ...base, deltaX: 40, metaKey: true })).toBeNull();
  },
};

/** A line-mode or page-mode wheel (some browsers) is scaled to pixels. */
export const LineAndPageModesAreScaled: Story = {
  play: async () => {
    await expect(sidewaysPan({ ...base, deltaX: 2, deltaMode: 1 })).toBe(40);
    await expect(sidewaysPan({ ...base, deltaX: 1, deltaMode: 2 })).toBe(400);
  },
};
