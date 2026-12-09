import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import cases from "./laneLabelCases.json";
import { laneLabel, shownLaneLabel } from "./laneLabels";
import type { LaneLabel } from "./types";
import { buildActor, LOCKED_ACTOR } from "./workflowFixtures";

/** The lane label rule the server shares, which has no screen of its own: each story's play is a test. */
const meta: Meta = {
  title: "Modules/WorkflowCapture/LaneLabelRule",
  render: () => <p>Tests of the words written on a pool or lane.</p>,
};
export default meta;

type Story = StoryObj;

export const LabelsAsTheServerDoes: Story = {
  play: async () => {
    for (const found of cases) {
      await expect(laneLabel(found.mode as LaneLabel, found.name, found.actor)).toBe(found.expected);
    }
  },
};

export const AnActorThatCannotBeOpenedLeavesTheName: Story = {
  play: async () => {
    await expect(shownLaneLabel("actor", { name: "Pilot", actor: LOCKED_ACTOR })).toBe("Pilot");
    await expect(shownLaneLabel("actor", { name: "Pilot", actor: null })).toBe("Pilot");
    await expect(shownLaneLabel("name_and_actor", { name: "Pilot", actor: buildActor() })).toBe("Pilot (Field pilot)");
  },
};
