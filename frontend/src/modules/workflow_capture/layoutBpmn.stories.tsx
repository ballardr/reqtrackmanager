/**
 * Module: modules/workflow_capture/layoutBpmn.stories
 *
 * The browser lays a BPMN view out as the server does, checked against the cases the server's tests also run
 * (`bpmnLayoutCases.json`).
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import cases from "./bpmnLayoutCases.json";
import { lineOverlaps } from "./connectionSeparation";
import { layout, type LayoutContentIn } from "./layoutBpmn";

const meta: Meta = { title: "Modules/WorkflowCapture/BpmnLayout" };
export default meta;

export const LaysOutAsTheServerDoes: StoryObj = {
  render: () => <p>{cases.cases.length} shared layout cases.</p>,
  play: async () => {
    for (const found of cases.cases) {
      await expect(layout(found.content as unknown as LayoutContentIn), found.name).toEqual(found.layout);
    }
  },
};

/** No two connections of any case run along one line (those that share a step may under Merge). */
export const NoTwoConnectionsRunAlongOneLine: StoryObj = {
  render: () => <p>{cases.cases.length} shared layout cases.</p>,
  play: async () => {
    for (const found of cases.cases) {
      const content = found.content as unknown as LayoutContentIn;
      const { flows } = layout(content);
      await expect(lineOverlaps(flows, content.connection_routing ?? "merge"), found.name).toEqual([]);
      for (const flow of flows) {
        const [[bx, by], [ex, ey]] = [flow.points[flow.points.length - 2], flow.points[flow.points.length - 1]];
        await expect(bx === ex || by === ey, `${found.name}: an arrow head lies along a straight last stretch`).toBe(true);
      }
    }
  },
};
