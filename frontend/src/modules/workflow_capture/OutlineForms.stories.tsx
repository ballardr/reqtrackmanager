import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { requiredCaptions } from "../../testing/requiredMarkers";
import { buildUser, withRouter, withStatefulAuth } from "../../testing/storybook-helpers";
import { DiagramFormModal, FlowFormModal, LaneFormModal, StageFormModal } from "./OutlineForms";
import { buildDiagram, buildStep } from "./workflowFixtures";

/** The diagram, lane, stage and connection forms of the outline: their required fields and what they save. */
const meta: Meta = {
  title: "Modules/WorkflowCapture/OutlineForms",
  decorators: [withStatefulAuth(buildUser()), withRouter("/")],
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj;

const saved = fn();
const dialog = async (name: string) => within(await within(document.body).findByRole("dialog", { name }));

export const NewDiagram: Story = {
  render: () => <DiagramFormModal onCancel={fn()} onSave={saved} />,
  play: async () => {
    const form = await dialog("New diagram");
    await expect(requiredCaptions(document.body)).toEqual(["Name"]);
    await userEvent.type(form.getByRole("textbox", { name: "Diagram name" }), "Exceptions");
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await expect(saved).toHaveBeenLastCalledWith("Exceptions", false, "written");
  },
};

export const NewBpmnDiagram: Story = {
  render: () => <DiagramFormModal onCancel={fn()} onSave={saved} />,
  play: async () => {
    const form = await dialog("New diagram");
    await userEvent.type(form.getByRole("textbox", { name: "Diagram name" }), "Process");
    await userEvent.selectOptions(form.getByRole("combobox", { name: "Kind" }), "bpmn");
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await expect(saved).toHaveBeenLastCalledWith("Process", false, "bpmn");
  },
};

/** The primary diagram is changed by marking another, so its own box cannot be cleared. */
export const EditThePrimaryDiagram: Story = {
  render: () => <DiagramFormModal initial={buildDiagram()} onCancel={fn()} onSave={saved} />,
  play: async () => {
    const form = await dialog("Edit diagram");
    await expect(form.getByRole("checkbox", { name: "Primary diagram" })).toBeDisabled();
  },
};

export const NewLane: Story = {
  render: () => <LaneFormModal onCancel={fn()} onSave={saved} />,
  play: async () => {
    const form = await dialog("New lane");
    await expect(requiredCaptions(document.body)).toEqual(["Name"]);
    await userEvent.type(form.getByRole("textbox", { name: "Lane name" }), "Reviewer");
    await userEvent.selectOptions(form.getByRole("combobox", { name: "Kind" }), "pool");
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await expect(saved).toHaveBeenLastCalledWith({ name: "Reviewer", kind: "pool" });
  },
};

export const NewConnection: Story = {
  render: () => <FlowFormModal diagram={buildDiagram()} fromStepId="step-1" onCancel={fn()} onSave={saved} />,
  play: async () => {
    const form = await dialog("New connection");
    await expect(requiredCaptions(document.body)).toEqual(["From step", "To step"]);
    await expect(form.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.selectOptions(form.getByRole("combobox", { name: "To step" }), "step-2");
    await userEvent.selectOptions(form.getByRole("combobox", { name: "Kind" }), "failure");
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await expect(saved).toHaveBeenLastCalledWith(
      { source_step_id: "step-1", target_step_id: "step-2", flow_kind: "failure", label: "" },
    );
  },
};

/** A BPMN diagram's connection joins what is on the drawing; a message connection is drawn between pools instead. */
export const NewBpmnConnection: Story = {
  render: () => (
    <FlowFormModal
      diagram={buildDiagram({
        kind: "bpmn",
        steps: [
          buildStep({ diagram_element_id: "Task_1" }),
          buildStep({ id: "step-2", unique_code: "STP-002", name: "Fly the pattern", diagram_element_id: null }),
        ],
      })}
      onCancel={fn()} onSave={saved}
    />
  ),
  play: async () => {
    const form = await dialog("New connection");
    const from = within(form.getByRole("combobox", { name: "From step" }));
    await expect(from.getByRole("option", { name: /Plan the flight/ })).toBeInTheDocument();
    await expect(from.queryByRole("option", { name: /Fly the pattern/ })).not.toBeInTheDocument();
    const kinds = within(form.getByRole("combobox", { name: "Kind" })).getAllByRole("option");
    await expect(kinds.map((option) => (option as HTMLOptionElement).value)).toEqual(["sequence", "association", "failure"]);
  },
};

export const NewBlueprintLane: Story = {
  render: () => <LaneFormModal blueprint onCancel={fn()} onSave={saved} />,
  play: async () => {
    const form = await dialog("New lane");
    await expect(requiredCaptions(document.body)).toEqual(["Name"]);
    await expect(form.queryByRole("combobox", { name: "Kind" })).not.toBeInTheDocument();
    await userEvent.type(form.getByRole("textbox", { name: "Lane name" }), "Kitchen");
    await userEvent.selectOptions(form.getByRole("combobox", { name: "Area" }), "backstage_actions");
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await expect(saved).toHaveBeenLastCalledWith({ name: "Kitchen", kind: "lane", area: "backstage_actions" });
  },
};

export const NewStage: Story = {
  render: () => <StageFormModal onCancel={fn()} onSave={saved} />,
  play: async () => {
    const form = await dialog("New stage");
    await expect(requiredCaptions(document.body)).toEqual(["Name"]);
    await expect(form.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.type(form.getByRole("textbox", { name: "Stage name" }), "Leave");
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await expect(saved).toHaveBeenLastCalledWith("Leave");
  },
};

/** A blueprint's connections have no failure kind. */
export const NewBlueprintConnection: Story = {
  render: () => <FlowFormModal diagram={buildDiagram({ kind: "service_blueprint" })} onCancel={fn()} onSave={saved} />,
  play: async () => {
    const form = await dialog("New connection");
    const kinds = within(form.getByRole("combobox", { name: "Kind" })).getAllByRole("option");
    await expect(kinds.map((option) => (option as HTMLOptionElement).value)).toEqual(["sequence", "message", "association"]);
  },
};
