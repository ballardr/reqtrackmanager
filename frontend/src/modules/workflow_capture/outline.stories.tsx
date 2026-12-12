/**
 * Module: modules/workflow_capture/outline.stories
 *
 * The browser reads an outline as the server does, checked against the cases the server's tests also run
 * (`outlineCases.json`).
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import cases from "./outlineCases.json";
import { resolve, type FlowIn, type LaneIn, type StepIn } from "./outline";

const meta: Meta = { title: "Modules/WorkflowCapture/OutlineResolution" };
export default meta;

export const ResolvesAsTheServerDoes: StoryObj = {
  render: () => <p>{cases.resolve.length} shared resolution cases.</p>,
  play: async () => {
    for (const found of cases.resolve) {
      const read = resolve(
        found.steps as unknown as StepIn[], found.lanes as unknown as LaneIn[],
        (found.flows as unknown as { source_id: string; target_id: string; kind: string }[]) as unknown as FlowIn[],
      );
      const effective = Object.fromEntries([...read.effective].map(([id, e]) => [id, [e.pool_id, e.lane_id, e.area_id, e.stage_id]]));
      // A case names the steps whose place it checks, as the server's test does.
      for (const [id, place] of Object.entries(found.effective)) await expect(effective[id], `${found.name}: ${id}`).toEqual(place);
      await expect(read.implied.map((i) => [i.source_id, i.target_id, i.kind]), found.name).toEqual(found.implied);
      await expect(read.order, found.name).toEqual(found.order);
      await expect(Object.fromEntries(read.numbers), found.name).toEqual(found.numbers);
      await expect(Object.fromEntries(read.event_looks), found.name).toEqual(found.event_looks);
    }
  },
};
