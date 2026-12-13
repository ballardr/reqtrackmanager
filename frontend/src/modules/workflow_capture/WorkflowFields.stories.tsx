import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, userEvent, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth } from "../../testing/storybook-helpers";
import { DEFAULT_SETTINGS, type WorkflowValues } from "./types";
import { WorkflowFields } from "./WorkflowFields";
import { mockSharedReads, PROJECT_ID } from "./workflowFixtures";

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

function Held({ start, error }: { start?: Partial<WorkflowValues>; error?: string }) {
  const [values, setValues] = useState<WorkflowValues>({
    title: "Inspect", purpose: "", description: "", ...DEFAULT_SETTINGS, owner: null, ...start,
  });
  return (
    <WorkflowFields
      scope={{ kind: "project", projectId: PROJECT_ID }} values={values} onChange={setValues} error={error}
    />
  );
}

const TOGGLE = { name: /^Advanced options.* section$/ };
const SETTING_NAMES = [
  "Lane labels", "Line names", "Connection routing", "Boundary event symbol", "Boundary event position", "Default failure mode",
];

/** The core fields are drawn first and the settings are behind a closed section. */
export const AdvancedOptionsClosedByDefault: Story = {
  render: () => <Held />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    for (const name of ["Workflow title", "Purpose", "Description"]) {
      await expect(canvas.getByRole("textbox", { name })).toBeInTheDocument();
    }
    await expect(canvas.getByText("Owner")).toBeInTheDocument();
    await expect(canvas.getByRole("button", TOGGLE)).toHaveAttribute("aria-expanded", "false");
    for (const name of SETTING_NAMES) await expect(canvas.queryByRole("combobox", { name })).not.toBeInTheDocument();
    await expect(canvas.getByRole("button", TOGGLE)).toHaveAccessibleName("Advanced options section");
    await expect(canvas.getByRole("button", TOGGLE)).not.toHaveClass("collapsible-bar--marked");
    await userEvent.click(canvas.getByRole("button", TOGGLE));
    await expect(canvas.getByRole("combobox", { name: "Lane labels" })).toBeInTheDocument();
    await expect(canvas.getByRole("button", TOGGLE)).toHaveAttribute("aria-expanded", "true");
  },
};

/** A changed setting is marked on the closed bar, so a closed section is not read as holding defaults. */
export const ChangedSettingIsMarkedWhileClosed: Story = {
  render: () => <Held start={{ boundary_symbol: "bolt" }} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("button", TOGGLE)).toHaveAttribute("aria-expanded", "false");
    await expect(canvas.getByRole("button", TOGGLE)).toHaveAccessibleName("Advanced options (1 changed) section");
    await expect(canvas.getByRole("button", TOGGLE)).toHaveClass("collapsible-bar--marked");
  },
};

/** A save error keeps the section open when a setting in it was changed. */
export const SaveErrorOpensChangedSettings: Story = {
  render: () => <Held start={{ default_failure_description: "Stop the line." }} error="The workflow could not be saved." />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("combobox", { name: "Lane labels" })).toBeInTheDocument();
    await expect(canvas.getByRole("button", TOGGLE)).toHaveAttribute("aria-disabled", "true");
  },
};

export const EveryField: Story = {
  render: () => <Held />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", TOGGLE));
    for (const name of ["Lane labels", "Connection routing"]) {
      await expect(canvas.getByRole("combobox", { name })).toBeInTheDocument();
    }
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
