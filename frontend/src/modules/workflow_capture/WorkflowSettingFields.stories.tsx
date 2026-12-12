import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, userEvent, within } from "storybook/test";

import { FormGrid } from "../../components/FormGrid";
import { buildUser, withRouter, withStatefulAuth } from "../../testing/storybook-helpers";
import { failureHandlerOptions } from "./failureHandlers";
import type { FailureSettings, SettingChoices } from "./types";
import { WorkflowFailureFields, WorkflowSettingChoices } from "./WorkflowSettingFields";
import { buildStep } from "./workflowFixtures";

const CHOICES: SettingChoices = {
  lane_label: "name", line_names: "header", connection_routing: "merge", boundary_symbol: "cross", boundary_position: "on_edge",
};

const STEPS = [
  buildStep({ id: "start", name: "Begin", step_type: "event", unique_code: "STP-001" }),
  buildStep({ id: "stop", name: "Stop the work", step_type: "user_task", unique_code: "STP-002" }),
];

function Held({ disabled = false, withSteps = true, start }: { disabled?: boolean; withSteps?: boolean; start?: FailureSettings }) {
  const [choices, setChoices] = useState(CHOICES);
  const [failure, setFailure] = useState<FailureSettings>(start ?? { default_failure_description: "", default_failure_step_id: null });
  return (
    <FormGrid minColumn="18rem">
      <WorkflowSettingChoices values={choices} disabled={disabled} onChange={(key, value) => setChoices({ ...choices, [key]: value })} />
      <WorkflowFailureFields
        values={failure} disabled={disabled} onChange={setFailure}
        handlers={withSteps ? failureHandlerOptions(STEPS, (code) => code) : undefined}
      />
    </FormGrid>
  );
}

/** The settings fields shared by the workflow form and the Configuration tab. */
const meta: Meta<typeof Held> = {
  title: "Modules/WorkflowCapture/WorkflowSettingFields",
  component: Held,
  decorators: [withStatefulAuth(buildUser()), withRouter("/")],
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof Held>;

export const EverySetting: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    for (const name of ["Lane labels", "Line names", "Connection routing", "Boundary event symbol", "Boundary event position"]) {
      await expect(canvas.getByRole("combobox", { name })).toBeEnabled();
    }
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Line names" }), "hidden");
    await expect(canvas.getByRole("combobox", { name: "Line names" })).toHaveValue("hidden");
  },
};

/** The handling step is offered once the failure mode is described, and lists every step but a note or data object. */
export const TheStepFollowsTheDescription: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("combobox", { name: "Failure handled by" })).toBeDisabled();
    await userEvent.type(canvas.getByRole("textbox", { name: "Default failure mode" }), "Stop.");
    const step = canvas.getByRole("combobox", { name: "Failure handled by" });
    await expect(step).toBeEnabled();
    await expect(within(step).getByRole("option", { name: /Begin/ })).toBeInTheDocument();
    await expect(within(step).getByRole("option", { name: "STP-002 Stop the work" })).toBeInTheDocument();
  },
};

/** A new workflow has no steps, so the handling step is not offered. */
export const NoStepWhenCreating: Story = {
  args: { withSteps: false },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByRole("combobox", { name: "Failure handled by" })).not.toBeInTheDocument();
  },
};

export const Unavailable: Story = {
  args: { disabled: true, start: { default_failure_description: "Stop.", default_failure_step_id: "stop" } },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("combobox", { name: "Lane labels" })).toBeDisabled();
    await expect(canvas.getByRole("combobox", { name: "Failure handled by" })).toBeDisabled();
  },
};
