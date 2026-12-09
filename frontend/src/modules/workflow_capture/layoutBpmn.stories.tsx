/**
 * Module: modules/workflow_capture/layoutBpmn.stories
 *
 * The browser lays a BPMN view out as the server does, checked against the cases the server's tests also run
 * (`bpmnLayoutCases.json`).
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import cases from "./bpmnLayoutCases.json";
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
