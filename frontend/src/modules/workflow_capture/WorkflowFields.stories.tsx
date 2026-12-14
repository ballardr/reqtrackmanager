import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, userEvent, waitFor, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth } from "../../testing/storybook-helpers";
import { DEFAULT_SETTINGS, type WorkflowValues } from "./types";
import { WorkflowFields } from "./WorkflowFields";
import { mockSharedReads, mockSharedReadsWithTypeRule, PROJECT_ID, TYPE_OPTIONS } from "./workflowFixtures";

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

function Held({ start }: { start?: Partial<WorkflowValues> }) {
  const [values, setValues] = useState<WorkflowValues>({
    title: "Inspect", purpose: "", description: "", ...DEFAULT_SETTINGS, owner: null, ...start,
  });
  return (
    <WorkflowFields
      scope={{ kind: "project", projectId: PROJECT_ID }} values={values} onChange={setValues}
    />
  );
}

const TOGGLE = { name: "Advanced options section" };
const SETTING_NAMES = [
  "Lane labels", "Line names", "Connection routing", "Boundary event symbol", "Boundary event position", "Default failure mode",
];

/** The core fields are drawn first and the settings are behind a closed section, even when one differs from its default. */
export const AdvancedOptionsClosedByDefault: Story = {
  render: () => <Held start={{ boundary_symbol: "bolt" }} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    for (const name of ["Workflow title", "Purpose", "Description"]) {
      await expect(canvas.getByRole("textbox", { name })).toBeInTheDocument();
    }
    await expect(canvas.getByText("Owner")).toBeInTheDocument();
    await expect(canvas.getByRole("button", TOGGLE)).toHaveAttribute("aria-expanded", "false");
    for (const name of SETTING_NAMES) await expect(canvas.queryByRole("combobox", { name })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", TOGGLE));
    await expect(canvas.getByRole("combobox", { name: "Lane labels" })).toBeInTheDocument();
    await expect(canvas.getByRole("button", TOGGLE)).toHaveAttribute("aria-expanded", "true");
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

const LINES = (count: number) => Array.from({ length: count }, (_, index) => `Line ${index + 1}`).join("\n");

/** A box's height in whole pixels. */
const heightOf = (element: HTMLElement) => Math.round(element.getBoundingClientRect().height);

/** An empty Description is three lines high, taller than the two-line Purpose, and grows as lines are typed. */
export const DescriptionIsThreeLinesAndGrows: Story = {
  beforeEach: () => { localStorage.setItem("reqtrack.markdownEditorView", "write"); },
  render: () => <Held />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const description = canvas.getByRole("textbox", { name: "Description" });
    const purpose = canvas.getByRole("textbox", { name: "Purpose" });
    const lineHeight = parseFloat(getComputedStyle(description).lineHeight);
    const empty = heightOf(description);
    await expect(Math.round((empty - heightOf(purpose)) / lineHeight)).toBe(1);
    await expect(empty).toBeLessThan(lineHeight * 4 + 40);
    await userEvent.click(description);
    await userEvent.paste(LINES(6));
    await waitFor(() => expect(heightOf(description)).toBeGreaterThan(empty + lineHeight * 2));
    await userEvent.clear(description);
    await waitFor(() => expect(heightOf(description)).toBe(empty));
  },
};

const TYPE_FIELD = { name: "Workflow type" };

/** The Type field offers each enabled type of the scope in its order, and choosing one (or none) is stored as the entry's id. */
export const TypeFieldOffersTheScopesTypes: Story = {
  render: () => <Held />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const type = await canvas.findByRole("combobox", TYPE_FIELD);
    await waitFor(() => expect(within(type).getAllByRole("option").map((o) => o.textContent)).toEqual(
      ["Select…", ...TYPE_OPTIONS.map((t) => t.name)],
    ));
    await expect(type).toHaveValue("");
    await userEvent.selectOptions(type, "type-user-interaction");
    await expect(type).toHaveValue("type-user-interaction");
    await userEvent.selectOptions(type, "");
    await expect(type).toHaveValue("");
  },
};

/** A saved workflow shows its type, and a type the list does not offer stays shown under its own name. */
export const TypeFieldShowsTheStoredType: Story = {
  render: () => <Held start={{ workflow_type_id: "type-field-operation" }} />,
  play: async ({ canvasElement }) => {
    const type = await within(canvasElement).findByRole("combobox", TYPE_FIELD);
    await waitFor(() => expect(type).toHaveValue("type-field-operation"));
  },
};

/** The `(?)` of the Type field describes every type with its definition, one per line. */
export const TypeHelpListsEveryDefinition: Story = {
  render: () => <Held />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("combobox", TYPE_FIELD);
    await waitFor(() => expect(canvas.getByRole("combobox", TYPE_FIELD).querySelectorAll("option").length).toBe(TYPE_OPTIONS.length + 1));
    await userEvent.hover(canvas.getByRole("button", { name: "Help: Type" }));
    const body = within(document.body);
    await expect(await body.findByText(/Data flow: How data moves between systems/)).toBeInTheDocument();
    await expect(body.getByText(/User interaction: How a person and a system exchange steps/)).toBeInTheDocument();
    await expect(body.getAllByText(/Field operation/).length).toBeGreaterThan(1);
  },
};

/** Where the project's rule needs a type when a workflow is created, the Type field is marked required. */
export const TypeFieldIsRequiredWhenTheRuleSaysSo: Story = {
  beforeEach: mockSharedReadsWithTypeRule("required_on_create"),
  render: () => <Held />,
  play: async ({ canvasElement }) => {
    const type = await within(canvasElement).findByRole("combobox", TYPE_FIELD);
    await waitFor(() => expect(type).toBeRequired());
  },
};
