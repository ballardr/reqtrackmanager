/**
 * Module: modules/workflow_capture/blueprintDrawing.stories
 *
 * The browser lays a service blueprint out as the server does for downloads, checked against the cases the server's
 * tests also run (`blueprintDrawingCases.json`).
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import cases from "./blueprintDrawingCases.json";
import { layout, type LayoutContent } from "./blueprintLayout";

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
