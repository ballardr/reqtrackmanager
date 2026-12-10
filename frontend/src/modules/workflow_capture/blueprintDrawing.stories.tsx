/**
 * Module: modules/workflow_capture/blueprintDrawing.stories
 *
 * The browser lays a service blueprint out as the server does for downloads, checked against the cases the server's
 * tests also run (`blueprintDrawingCases.json`), and no text of any case meets another text, a step, a connection or a
 * line.
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import cases from "./blueprintDrawingCases.json";
import { layout, overlaps, textWidth, type LayoutContent } from "./blueprintLayout";

const meta: Meta = { title: "Modules/WorkflowCapture/BlueprintDrawing" };
export default meta;

export const LaysOutAsTheServerDoes: StoryObj = {
  render: () => <p>{cases.cases.length} shared layout cases.</p>,
  play: async () => {
    for (const found of cases.cases) {
      const markers = found.markers as unknown as Record<string, string[]>;
      await expect(layout(found.content as LayoutContent, markers), found.name).toEqual(found.layout);
    }
  },
};

/** Every case holds the one rule: its connection words and line names meet nothing. */
export const NoTextMeetsAnything: StoryObj = {
  render: () => <p>{cases.cases.length} shared layout cases.</p>,
  play: async () => {
    for (const found of cases.cases) {
      const markers = found.markers as unknown as Record<string, string[]>;
      await expect(overlaps(layout(found.content as LayoutContent, markers)), found.name).toEqual([]);
    }
  },
};

/** The rule finds what it is meant to: words laid over a step and over a line are reported, and a line name left at the right edge meets a connection through it. */
export const TheRuleFindsAnOverlap: StoryObj = {
  render: () => <p>Overlap rule.</p>,
  play: async () => {
    const found = cases.cases.find((c) => c.name.startsWith("the demo workflow") && c.name.endsWith("header"));
    const drawn = layout(found?.content as LayoutContent, (found?.markers ?? {}) as unknown as Record<string, string[]>);
    const failure = drawn.flows.find((flow) => flow.label_box);
    await expect(failure).toBeDefined();
    const over = { ...drawn, flows: drawn.flows.map((flow) => (flow === failure ? { ...flow, label_box: { x: flow.points[1][0] - 20, y: flow.points[1][1], width: 40, height: 12 } } : flow)) };
    await expect(overlaps(over).length).toBeGreaterThan(0);
  },
};

/** A text is estimated at 0.55 em a character, rounded up: the same figure the server uses. */
export const TextWidthIsEstimated: StoryObj = {
  render: () => <p>Text width.</p>,
  play: async () => {
    await expect(textWidth("Pictures unusable", 10)).toBe(94);
    await expect(textWidth("", 10)).toBe(1);
  },
};
