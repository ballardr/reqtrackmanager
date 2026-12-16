import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import cases from "./bpmnDrawingCases.json";
import { otherTitle } from "./bpmnNotation";
import type { DrawnType } from "./outline";
import type { BoundarySymbol, EventTrigger } from "./types";
import { route, type Box, type RouteEnds } from "./bpmnRouting";
import { errorBoundarySvg, labelPlace, shapeSvg, wrapLabel } from "./bpmnShapes";

/** The drawing rules the server shares, which have no screen of their own: each story's play is a test. */
const meta: Meta = {
  title: "Modules/WorkflowCapture/BpmnDrawingRules",
  render: () => <p>Tests of routing connections, drawing shapes and wrapping labels.</p>,
};
export default meta;

type Story = StoryObj;

const box = ([x, y, width, height]: number[]): Box => ({ x, y, width, height });

export const RoutesAsTheServerDoes: Story = {
  play: async () => {
    for (const found of cases.routes) {
      const points = route(box(found.a), box(found.b), found.kind, found.ends as RouteEnds);
      await expect([found.name, points.map((p) => [p.x, p.y])]).toEqual([found.name, found.points]);
    }
  },
};

export const DrawsShapesAsTheServerDoes: Story = {
  play: async () => {
    for (const found of cases.shapes) {
      await expect(shapeSvg(found.type as DrawnType, found.width, found.height, ("trigger" in found ? found.trigger : "none") as EventTrigger)).toBe(found.svg);
    }
    for (const found of cases.errorBoundaries) {
      await expect(errorBoundarySvg(found.width, found.height, found.symbol as BoundarySymbol)).toBe(found.svg);
    }
  },
};

export const WrapsAndPlacesLabelsAsTheServerDoes: Story = {
  play: async () => {
    for (const found of cases.wraps) {
      await expect(wrapLabel(found.text, found.perLine, found.lines)).toEqual(found.wrapped);
    }
    for (const found of cases.labels) {
      const { lines, block } = labelPlace(found.type as DrawnType, found.name, found.width, found.height);
      await expect([found.type, lines, block]).toEqual([found.type, found.lines, found.block]);
    }
    for (const found of cases.otherTitles) {
      await expect(otherTitle(found.tag, found.name)).toBe(found.title);
    }
  },
};
