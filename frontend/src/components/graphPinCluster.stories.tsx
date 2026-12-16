import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import type { GraphCanvasPin } from "./GraphCanvas";
import { clusterPins, GRAPH_PIN_CLUSTER_CELL_PX } from "./graphPinCluster";

function Host() {
  return <p>Runs the canvas's pin grouping rule over its cases.</p>;
}

const meta: Meta<typeof Host> = { title: "Components/GraphPinCluster", component: Host };
export default meta;

type Story = StoryObj<typeof Host>;

function at(id: string, x: number, y: number, extra: Partial<GraphCanvasPin> = {}) {
  return { pin: { id, x, y, cluster: true, ...extra } as GraphCanvasPin, x, y };
}

/** Pins further apart than a cell stay on their own at full zoom. */
export const FarPinsStayApart: Story = {
  play: async () => {
    const { singles, clusters } = clusterPins([at("a", 10, 10), at("b", 200, 10), at("c", 10, 300)], 1);
    await expect(clusters).toHaveLength(0);
    await expect(singles.map((s) => s.pin.id)).toEqual(["a", "b", "c"]);
  },
};

/** Pins that share a cell become one group at their mean place, and a pin alone in its cell stays single. */
export const PinsInOneCellAreOneGroup: Story = {
  play: async () => {
    const { singles, clusters } = clusterPins([at("a", 4, 4), at("b", 12, 20), at("c", 300, 300)], 1);
    await expect(clusters).toHaveLength(1);
    await expect(clusters[0].pins.map((p) => p.id)).toEqual(["a", "b"]);
    await expect(clusters[0].x).toBe(8);
    await expect(clusters[0].y).toBe(12);
    await expect(singles.map((s) => s.pin.id)).toEqual(["c"]);
  },
};

/** The cell is in canvas units: the same pins group when zoomed out and separate when zoomed in, and a pan (which moves no pin) changes nothing. */
export const OnlyZoomRegroups: Story = {
  play: async () => {
    const pins = [at("a", 10, 10), at("b", 40, 10)];
    await expect(clusterPins(pins, 0.5).clusters).toHaveLength(1);
    await expect(clusterPins(pins, 1).clusters).toHaveLength(0);
    await expect(clusterPins(pins, 0.5)).toEqual(clusterPins(pins, 0.5));
    await expect(GRAPH_PIN_CLUSTER_CELL_PX).toBeGreaterThan(28);
  },
};

/** Pins at one place overlap at every zoom, so they stay a group however far the canvas is zoomed in. */
export const PinsAtOnePlaceAlwaysGroup: Story = {
  play: async () => {
    for (const zoom of [0.2, 1, 2]) await expect(clusterPins([at("a", 50, 50), at("b", 50, 50)], zoom).clusters).toHaveLength(1);
  },
};

/** A pin that does not opt in (an open thread, the one being written, a child step marker) is never grouped, and keeps its place in the order. */
export const OptedOutPinsAreNeverGrouped: Story = {
  play: async () => {
    const { singles, clusters } = clusterPins([at("a", 4, 4), at("open", 6, 6, { cluster: false }), at("c", 8, 8), at("d", 5, 5, { cluster: undefined })], 1);
    await expect(clusters).toHaveLength(1);
    await expect(clusters[0].pins.map((p) => p.id)).toEqual(["a", "c"]);
    await expect(singles.map((s) => s.pin.id)).toEqual(["open", "d"]);
  },
};

/** A pin hidden at this zoom neither joins a group nor makes one. */
export const AHiddenPinIsLeftOut: Story = {
  play: async () => {
    const scaling = { hideBelowZoom: 0.4, minScale: 0.6 };
    const { clusters } = clusterPins([at("a", 4, 4, { scaling }), at("b", 6, 6)], 0.3);
    await expect(clusters).toHaveLength(0);
  },
};
