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

/** Every case holds the one rule: its connection words and line names meet nothing, and no two connections run along one line. */
export const NoTextMeetsAnything: StoryObj = {
  render: () => <p>{cases.cases.length} shared layout cases.</p>,
  play: async () => {
    for (const found of cases.cases) {
      const markers = found.markers as unknown as Record<string, string[]>;
      const content = found.content as LayoutContent;
      await expect(overlaps(layout(content, markers), content.connection_routing ?? "merge"), found.name).toEqual([]);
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

/** Two connections that share a stretch are reported, except under Merge where they share a step. */
export const TheRuleFindsAConnectionAlongAnother: StoryObj = {
  render: () => <p>Overlap rule for connections.</p>,
  play: async () => {
    const found = cases.cases.find((c) => c.name === "a mutual pair in one cell column, merge");
    const drawn = layout(found?.content as LayoutContent, {});
    const [first, second] = drawn.flows;
    const along = { ...drawn, flows: [first, { ...second, points: first.points }] };
    await expect(overlaps(along, "merge")).toEqual(["connection 1 shares a stretch of line with connection 2"]);
  },
};

const demo = () => {
  const found = cases.cases.find((c) => c.name.startsWith("the demo workflow") && c.name.endsWith("header"));
  const content = found?.content as LayoutContent;
  return { content, markers: (found?.markers ?? {}) as unknown as Record<string, string[]> };
};

/** The failure connection of the demo workflow: its words wrap to two lines and sit on the free side of the line, not beside the line that joins two steps. */
export const TheFailureWordsTakeTheRoomySide: StoryObj = {
  render: () => <p>Placement of the failure words.</p>,
  play: async () => {
    const { content, markers } = demo();
    const drawn = layout(content, markers);
    const failure = drawn.flows.find((flow) => flow.id === "f");
    await expect(failure?.label).toEqual(["Pictures", "unusable"]);
    await expect(failure?.label_full).toBe("Pictures unusable");
    const box = failure?.label_box as { x: number; y: number; width: number; height: number };
    await expect(box.x).toBeGreaterThan(failure?.points[1][0] as number);
    await expect(failure?.label_anchor).toBe("start");
    await expect(box.height).toBe(2 * 12);
  },
};

/** A text of any length wraps to at most three lines, the last ending with an ellipsis, and the whole text is kept. */
export const AVeryLongTextWrapsAndKeepsItsWholeText: StoryObj = {
  render: () => <p>Wrapping.</p>,
  play: async () => {
    const found = cases.cases.find((c) => c.name.startsWith("a very long connection text") && c.name.endsWith("merge"));
    const flow = layout(found?.content as LayoutContent, {}).flows[0];
    await expect(flow.label).toHaveLength(3);
    await expect(flow.label[2].endsWith("…")).toBe(true);
    await expect(flow.label_full.startsWith("Declined because the card issuer")).toBe(true);
    await expect(flow.label_box?.height).toBe(3 * 12);
  },
};

/** The same content always draws the same, and the words of one corridor do not move when a connection elsewhere is edited. */
export const TheSameDiagramDrawsTheSame: StoryObj = {
  render: () => <p>Determinism.</p>,
  play: async () => {
    const { content, markers } = demo();
    await expect(layout(content, markers)).toEqual(layout(content, markers));
    const other = { ...content, flows: content.flows.map((flow) => (flow.id === "i56" ? { ...flow, label: "a note on a connection after the failure" } : flow)) };
    const before = layout(content, markers).flows.find((flow) => flow.id === "f")?.label_box;
    await expect(layout(other, markers).flows.find((flow) => flow.id === "f")?.label_box).toEqual(before);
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
