import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { STRESS_TEXT } from "../../testing/stressFixtures";
import { StepPanel } from "./StepPanel";
import { buildStep, mockSharedReads, PROJECT_ID } from "./workflowFixtures";

/** A step's side panel: its fields, and in a project its tags, links and comments. */
const meta: Meta<typeof StepPanel> = {
  title: "Modules/WorkflowCapture/StepPanel",
  component: StepPanel,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  beforeEach: mockSharedReads,
  args: { step: buildStep({ description: "The pilot **plans** the route." }), onClose: fn() },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof StepPanel>;

const panel = async () => within(await within(document.body).findByRole("dialog", { name: "Step STP-001" }));

export const InAProject: Story = {
  args: { projectId: PROJECT_ID },
  play: async () => {
    const shown = await panel();
    await expect(shown.getByRole("heading", { name: "Plan the flight" })).toBeInTheDocument();
    await expect(shown.getByText("User task")).toBeInTheDocument();
    await expect(await shown.findByRole("heading", { name: "Comments" })).toBeInTheDocument();
  },
};

/** The organisation's pages have no project, so no tags, links or comments. */
export const ReadOnlyForTheOrganisation: Story = {
  play: async () => {
    const shown = await panel();
    await expect(shown.queryByRole("heading", { name: "Comments" })).not.toBeInTheDocument();
  },
};

/** An event that waits for something names the trigger and what it waits for; an event with none shows no trigger. */
export const AnEventShowsWhatItWaitsFor: Story = {
  args: { step: buildStep({ step_type: "event", trigger: "timer", trigger_detail: "3 days" }) },
  play: async () => {
    const shown = await panel();
    await expect(shown.getByText("Timer: 3 days")).toBeInTheDocument();
  },
};

export const AnEventWithNoTriggerShowsNone: Story = {
  args: { step: buildStep({ step_type: "event" }) },
  play: async () => {
    const shown = await panel();
    await expect(shown.queryByText("Trigger")).not.toBeInTheDocument();
  },
};

/** A step in a stage also names it. */
export const InAStage: Story = {
  args: { step: buildStep({ stage_id: "stage-1", stage_name: "Arrive" }) },
  play: async () => {
    const shown = await panel();
    await expect(shown.getByText("Arrive")).toBeInTheDocument();
  },
};

/** Where the viewer may change the step, the panel shows the fields given instead of the text. */
export const Editing: Story = {
  args: { editing: <p>Editable fields</p> },
  play: async () => {
    const shown = await panel();
    await expect(shown.getByText("Editable fields")).toBeInTheDocument();
    await expect(shown.queryByRole("heading", { name: "Plan the flight" })).not.toBeInTheDocument();
  },
};

export const LongText: Story = {
  args: { step: buildStep({ name: STRESS_TEXT.word, lane_name: STRESS_TEXT.word, pool_name: STRESS_TEXT.word, stage_name: STRESS_TEXT.word, description: "" }) },
  play: async () => {
    const dialog = await within(document.body).findByRole("dialog", { name: "Step STP-001" });
    await expect(dialog.scrollWidth).toBeLessThanOrEqual(dialog.clientWidth + 1);
  },
};
