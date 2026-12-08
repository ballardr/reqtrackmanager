import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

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
  args: { projectId: PROJECT_ID, onEdit: fn() },
  play: async ({ args }) => {
    const shown = await panel();
    await expect(shown.getByRole("heading", { name: "Plan the flight" })).toBeInTheDocument();
    await expect(shown.getByText("User task")).toBeInTheDocument();
    await expect(await shown.findByRole("heading", { name: "Comments" })).toBeInTheDocument();
    await userEvent.click(shown.getByRole("button", { name: "Edit step" }));
    await expect(args.onEdit).toHaveBeenCalled();
  },
};

/** The organisation's pages have no project, so no tags, links or comments, and a reader has no Edit. */
export const ReadOnlyForTheOrganisation: Story = {
  play: async () => {
    const shown = await panel();
    await expect(shown.queryByRole("button", { name: "Edit step" })).not.toBeInTheDocument();
    await expect(shown.queryByRole("heading", { name: "Comments" })).not.toBeInTheDocument();
  },
};

/** A service blueprint's step also names its stage. */
export const OfAServiceBlueprint: Story = {
  args: { step: buildStep({ step_type: "blueprint_step", stage_id: "stage-1", stage_name: "Arrive" }) },
  play: async () => {
    const shown = await panel();
    await expect(shown.getByText("Arrive")).toBeInTheDocument();
  },
};

export const LongText: Story = {
  args: { step: buildStep({ name: STRESS_TEXT.word, lane_name: STRESS_TEXT.word, description: "" }) },
  play: async () => {
    const dialog = await within(document.body).findByRole("dialog", { name: "Step STP-001" });
    await expect(dialog.scrollWidth).toBeLessThanOrEqual(dialog.clientWidth + 1);
  },
};
