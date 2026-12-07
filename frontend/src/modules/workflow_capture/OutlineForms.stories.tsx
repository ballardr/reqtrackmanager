import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { requiredCaptions } from "../../testing/requiredMarkers";
import { buildUser, withRouter, withStatefulAuth } from "../../testing/storybook-helpers";
import { DiagramFormModal, FlowFormModal, LaneFormModal } from "./OutlineForms";
import { buildDiagram } from "./workflowFixtures";

/** The diagram, lane and connection forms of the outline: their required fields and what they save. */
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
    await expect(saved).toHaveBeenLastCalledWith("Exceptions", false);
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
