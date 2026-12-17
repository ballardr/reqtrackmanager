import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import { pinScale } from "./graphPinScale";

function Host() {
  return <p>Runs the canvas's pin size rule over its cases.</p>;
}

const meta: Meta<typeof Host> = { title: "Components/GraphPinScale", component: Host };
export default meta;

type Story = StoryObj<typeof Host>;

const SCALING = { hideBelowZoom: 0.4, minScale: 0.6 };

/** A pin with no scaling rule keeps its size and stays offered at every zoom. */
export const AFixedPinKeepsItsSizeAtEveryZoom: Story = {
  play: async () => {
    for (const zoom of [0.1, 0.25, 1, 2]) await expect(pinScale(zoom)).toBe(1);
  },
};

/** A scaling pin is full size from zoom 1, shrinks in a straight line to its minimum and is not offered below the hiding zoom. */
export const AScalingPinShrinksThenIsHidden: Story = {
  play: async () => {
    await expect(pinScale(2, SCALING)).toBe(1);
    await expect(pinScale(1, SCALING)).toBe(1);
    await expect(pinScale(0.7, SCALING)).toBeCloseTo(0.8, 5);
    await expect(pinScale(0.4, SCALING)).toBeCloseTo(0.6, 5);
    await expect(pinScale(0.399, SCALING)).toBeNull();
    await expect(pinScale(0.1, SCALING)).toBeNull();
  },
};

/** A rule whose hiding zoom is 1 or more draws the pin at full size where it is offered, never dividing by zero. */
export const ADegenerateRuleStaysFullSize: Story = {
  play: async () => {
    await expect(pinScale(1, { hideBelowZoom: 1, minScale: 0.5 })).toBe(1);
    await expect(pinScale(0.99, { hideBelowZoom: 1, minScale: 0.5 })).toBeNull();
  },
};
