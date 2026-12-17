import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import { clampZoom, fitZoom, pinchZoom, scrollToKeepPoint, stepZoom, ZOOM_MAX, ZOOM_MIN } from "./blueprintZoom";

function Host() {
  return <p>Runs the blueprint grid's zoom rules over their cases.</p>;
}

const meta: Meta<typeof Host> = { title: "Modules/WorkflowCapture/BlueprintZoom", component: Host };
export default meta;

type Story = StoryObj<typeof Host>;

/** A step in or out multiplies by one factor, stops at the limits and returns to the same values. */
export const StepsStopAtTheLimits: Story = {
  play: async () => {
    await expect(stepZoom(1, 1)).toBe(1.25);
    await expect(stepZoom(1, -1)).toBe(0.8);
    await expect(stepZoom(stepZoom(1, 1), -1)).toBe(1);
    await expect(stepZoom(ZOOM_MAX, 1)).toBe(ZOOM_MAX);
    await expect(stepZoom(ZOOM_MIN, -1)).toBe(ZOOM_MIN);
    await expect(clampZoom(9)).toBe(ZOOM_MAX);
    await expect(clampZoom(0)).toBe(ZOOM_MIN);
    await expect(clampZoom(Number.NaN)).toBe(1);
  },
};

/** Fit shrinks a grid that is too big, leaves one that fits alone, and rounds down so it never overhangs. */
export const FitNeverEnlargesAndNeverOverhangs: Story = {
  play: async () => {
    await expect(fitZoom(2000, 800, 1000, 700)).toBe(0.5);
    await expect(fitZoom(600, 2000, 1000, 500)).toBe(0.25);
    await expect(fitZoom(900, 400, 1000, 700)).toBe(1);
    const zoom = fitZoom(1234, 567, 1000, 700);
    await expect(1234 * zoom).toBeLessThanOrEqual(1000);
    await expect(fitZoom(100000, 100, 500, 500)).toBe(ZOOM_MIN);
    await expect(fitZoom(0, 0, 500, 500)).toBe(1);
  },
};

/** A pinch outward zooms in, inward zooms out, and one large wheel turn is no more than one bounded step. */
export const PinchFollowsTheFingers: Story = {
  play: async () => {
    await expect(pinchZoom(1, -10)).toBeGreaterThan(1);
    await expect(pinchZoom(1, 10)).toBeLessThan(1);
    await expect(pinchZoom(1, 0)).toBe(1);
    await expect(pinchZoom(1, -400)).toBe(pinchZoom(1, -40));
    await expect(pinchZoom(ZOOM_MAX, -40)).toBe(ZOOM_MAX);
  },
};

/** The scroll that keeps the point under the pointer: none when it did not move, the difference when it did. */
export const ScrollKeepsThePointUnderThePointer: Story = {
  play: async () => {
    // The grid's edge is at 100 and the point at grid 200 sits under a pointer at 300 at zoom 1.
    await expect(scrollToKeepPoint(100, 300, 200, 1)).toBe(0);
    // Zoomed to 2 with the edge still at 100, the point would be at 500: scroll 200 to bring it back.
    await expect(scrollToKeepPoint(100, 300, 200, 2)).toBe(200);
    // Zoomed to 0.5: the point would be at 200, so scroll back by 100.
    await expect(scrollToKeepPoint(100, 300, 200, 0.5)).toBe(-100);
  },
};
