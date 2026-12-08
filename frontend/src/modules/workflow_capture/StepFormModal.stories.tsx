import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { requiredCaptions } from "../../testing/requiredMarkers";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { StepFormModal } from "./StepFormModal";
import { buildDiagram, buildStep, mockSharedReads, PROJECT_ID } from "./workflowFixtures";

/** The create and edit form of a step. */
const meta: Meta<typeof StepFormModal> = {
  title: "Modules/WorkflowCapture/StepFormModal",
  component: StepFormModal,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  beforeEach: mockSharedReads,
  args: { diagram: buildDiagram(), projectId: PROJECT_ID, onCancel: fn(), onSave: fn() },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof StepFormModal>;

const dialog = async (name: string) => within(await within(document.body).findByRole("dialog", { name }));

export const Creating: Story = {
  play: async ({ args }) => {
    const form = await dialog("New step");
    await expect(requiredCaptions(document.body)).toEqual(["Name"]);
    await expect(form.getByRole("button", { name: "Save" })).toBeDisabled();
    await expect(form.queryByRole("option", { name: "Blueprint step" })).not.toBeInTheDocument();
    await userEvent.type(form.getByRole("textbox", { name: "Step name" }), "Upload the images");
    await userEvent.selectOptions(form.getByRole("combobox", { name: "Type" }), "service_task");
    await userEvent.selectOptions(form.getByRole("combobox", { name: "Lane" }), "lane-1");
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await expect(args.onSave).toHaveBeenCalledWith(
      { name: "Upload the images", description: "", step_type: "service_task", lane_id: "lane-1" }, [], [],
    );
  },
};

export const Editing: Story = {
  args: { initial: buildStep() },
  play: async () => {
    const form = await dialog("Edit STP-001");
    await expect(form.getByRole("textbox", { name: "Step name" })).toHaveValue("Plan the flight");
    await expect(form.getByRole("combobox", { name: "Type" })).toHaveValue("user_task");
  },
};

export const InAServiceBlueprint: Story = {
  args: { diagram: buildDiagram({ kind: "service_blueprint", stages: [{ id: "stage-1", name: "Arrive", position: 0 }] }) },
  play: async ({ args }) => {
    const form = await dialog("New step");
    await expect(form.getByRole("combobox", { name: "Type" })).toHaveValue("blueprint_step");
    await userEvent.type(form.getByRole("textbox", { name: "Step name" }), "Walk in");
    await userEvent.selectOptions(form.getByRole("combobox", { name: "Lane" }), "lane-1");
    await userEvent.selectOptions(form.getByRole("combobox", { name: "Stage" }), "stage-1");
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await expect(args.onSave).toHaveBeenCalledWith(
      { name: "Walk in", description: "", step_type: "blueprint_step", lane_id: "lane-1", stage_id: "stage-1" }, [], [],
    );
  },
};

/** A BPMN diagram has no lanes. */
export const InABpmnDiagram: Story = {
  args: { diagram: buildDiagram({ kind: "bpmn", lanes: [] }) },
  play: async () => {
    const form = await dialog("New step");
    await expect(form.getByRole("combobox", { name: "Type" })).toBeInTheDocument();
    await expect(form.queryByRole("combobox", { name: "Lane" })).not.toBeInTheDocument();
  },
};
