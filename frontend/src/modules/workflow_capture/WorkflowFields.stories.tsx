import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, userEvent, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth } from "../../testing/storybook-helpers";
import type { WorkflowValues } from "./types";
import { WorkflowFields } from "./WorkflowFields";
import { fakeWorkflowApi, mockSharedReads, PROJECT_ID } from "./workflowFixtures";

/** The field group the create and edit forms of a workflow share. */
const meta: Meta<typeof WorkflowFields> = {
  title: "Modules/WorkflowCapture/WorkflowFields",
  component: WorkflowFields,
  decorators: [withStatefulAuth(buildUser()), withRouter("/")],
  beforeEach: mockSharedReads,
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof WorkflowFields>;

function Held() {
  const [values, setValues] = useState<WorkflowValues>({
    title: "Inspect", purpose: "", description: "", perspective: "current", lane_label: "name", line_names: "header", connection_routing: "merge", boundary_symbol: "cross", boundary_position: "on_edge",
    derived_from_workflow_id: null, owner: null,
    default_failure_description: "", default_failure_step_id: null,
  });
  return (
    <WorkflowFields
      client={fakeWorkflowApi()} scope={{ kind: "project", projectId: PROJECT_ID }} values={values} onChange={setValues}
    />
  );
}

export const EveryField: Story = {
  render: () => <Held />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    for (const name of ["Perspective", "Derived from", "Lane labels", "Connection routing"]) {
      await expect(canvas.getByRole("combobox", { name })).toBeInTheDocument();
    }
    const source = within(canvas.getByRole("combobox", { name: "Derived from" }));
    await expect(await source.findByRole("option", { name: /WFL-100 .*\(organisation\)/ })).toBeInTheDocument();
    const labels = canvas.getByRole("combobox", { name: "Lane labels" });
    await expect(within(labels).getAllByRole("option").map((o) => o.textContent)).toEqual(["Lane name", "Lane name and actor", "Actor"]);
    await userEvent.selectOptions(labels, "name_and_actor");
    await expect(labels).toHaveValue("name_and_actor");
    const routing = canvas.getByRole("combobox", { name: "Connection routing" });
    await expect(routing).toHaveValue("merge");
    await expect(within(routing).getAllByRole("option").map((o) => o.textContent)).toEqual(["Merge", "Separate"]);
    const symbol = canvas.getByRole("combobox", { name: "Boundary event symbol" });
    await expect(symbol).toHaveValue("cross");
    await expect(within(symbol).getAllByRole("option").map((o) => o.textContent)).toEqual(["Cross", "Lightning bolt", "Exclamation mark"]);
    const position = canvas.getByRole("combobox", { name: "Boundary event position" });
    await expect(position).toHaveValue("on_edge");
    await expect(within(position).getAllByRole("option").map((o) => o.textContent)).toEqual(["On the edge", "Outside the edge"]);
    await userEvent.type(canvas.getByRole("textbox", { name: "Workflow title" }), " a turbine");
    await expect(canvas.getByRole("textbox", { name: "Workflow title" })).toHaveValue("Inspect a turbine");
  },
};
