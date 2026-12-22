import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { ApiError, api } from "../../api/client";
import { openAddDialog, withToast } from "../../testing/storybook-helpers";
import type { WorkflowTypeDefinition, WorkflowTypeOption } from "./types";
import { OrgWorkflowTypesPanel, ProjectWorkflowTypesPanel } from "./WorkflowTypePanels";
import { withOpenSettingCards } from "./settingCardsStory";
import { ORG_ID, PROJECT_ID } from "./workflowFixtures";

const PROJECT_BASE = `/api/v1/projects/${PROJECT_ID}/modules/workflow_capture/workflow-types`;
const ORG_BASE = `/api/v1/orgs/${ORG_ID}/modules/workflow_capture/workflow-types`;

/** A stateful stand-in for the project's endpoints: the list, hide, restore and delete-while-in-use. */
function mockProject(initial: WorkflowTypeOption[]) {
  let items = initial;
  let hidden: WorkflowTypeOption[] = [];
  spyOn(api, "get").mockImplementation(async (path: string) =>
    path.endsWith("/hidden") ? hidden.map((h) => ({ id: h.id, name: h.name })) : items,
  );
  spyOn(api, "post").mockImplementation(async (path: string, body?: unknown) => {
    if (path.endsWith("/restore")) {
      const ids = (body as { org_type_ids: string[] | null }).org_type_ids;
      const back = hidden.filter((h) => !ids || ids.includes(h.id));
      hidden = hidden.filter((h) => !back.includes(h));
      items = [...items, ...back];
      return { restored: back };
    }
    const payload = body as { name: string; display_order: number | null; definition?: string | null };
    const created = {
      id: `local-${items.length + 1}`, name: payload.name, display_order: payload.display_order ?? 0, is_enabled: true,
      source: "project_local" as const, definition: payload.definition ?? null,
    };
    items = [...items, created];
    return created;
  });
  spyOn(api, "put").mockImplementation(async (path: string, body?: unknown) => {
    const id = path.split("/workflow-types/")[1];
    items = items.map((i) => (i.id === id ? { ...i, ...(body as object), source: i.source === "org" ? "project_override" : i.source } : i));
    return items.find((i) => i.id === id);
  });
  spyOn(api, "delete").mockImplementation(async (path: string) => {
    const id = path.split("/workflow-types/")[1];
    const row = items.find((i) => i.id === id);
    if (row?.name === "Field operation") throw new ApiError(409, "This Workflow type is still in use and cannot be removed.");
    if (row && row.source !== "project_local") hidden = [...hidden, row];
    items = items.filter((i) => i.id !== id);
  });
}

const DATA_FLOW: WorkflowTypeOption = {
  id: "type-data-flow", name: "Data flow", display_order: 0, is_enabled: true, source: "org",
  definition: "How data moves between systems, stores and processes.",
};
const FIELD: WorkflowTypeOption = {
  id: "local-1", name: "Field operation", display_order: 1, is_enabled: true, source: "project_local", definition: null,
};

/** The two administration lists of Workflow settings: the organisation's types and a project's view of them. */
const meta: Meta<typeof ProjectWorkflowTypesPanel> = {
  title: "Modules/WorkflowCapture/WorkflowTypePanels",
  component: ProjectWorkflowTypesPanel,
  args: { projectId: PROJECT_ID },
  decorators: [withOpenSettingCards, withToast()],
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof ProjectWorkflowTypesPanel>;

/** An organisation type, one the project only has and each type's definition. */
export const ProjectList: Story = {
  beforeEach: () => mockProject([DATA_FLOW, FIELD]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByDisplayValue("Data flow")).toBeInTheDocument());
    await expect(canvas.getByDisplayValue("Field operation")).toBeInTheDocument();
    await expect(canvas.getAllByRole("textbox", { name: "Project Workflow type definition" }).length).toBeGreaterThan(0);
    await expect(canvas.getByText("Org default")).toBeInTheDocument();
    await expect(canvas.getByText("Project only")).toBeInTheDocument();
  },
};

/** The card's heading carries the explanation as its (?) and the Add control; the table has Source and Enabled as headed
 * columns and no paragraph above it. */
export const ProjectCardHeading: Story = {
  beforeEach: () => mockProject([DATA_FLOW, FIELD]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByDisplayValue("Data flow")).toBeInTheDocument());
    const bar = canvas.getByRole("button", { name: "Workflow types section" });
    const add = canvas.getByRole("button", { name: "Add project-only Workflow type" });
    await expect(bar).not.toContainElement(add);
    await expect(add.closest(".card")).toBe(bar.closest(".card"));
    await expect(canvas.getByRole("button", { name: "Help: Workflow types" })).toBeInTheDocument();
    for (const heading of ["Name", "Definition", "Source", "Enabled"]) await expect(canvas.getByText(heading, { selector: ".definition-grid__head" })).toBeInTheDocument();
    await expect(canvas.queryByText(/This project's workflow types:/)).not.toBeInTheDocument();
    await expect(canvas.getByRole("switch", { name: "Enabled: Data flow" })).toBeInTheDocument();
  },
};

/** A project adds a type of its own, with the definition it writes. */
export const ProjectAddsAType: Story = {
  beforeEach: () => mockProject([DATA_FLOW]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const dialog = await openAddDialog(canvas, "Add project-only Workflow type");
    await userEvent.type(dialog.getByRole("textbox", { name: "Name" }), "Field operation");
    await userEvent.click(dialog.getByRole("button", { name: "Add" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      PROJECT_BASE, { name: "Field operation", display_order: 1, definition: null },
    ));
    await waitFor(() => expect(canvas.getByDisplayValue("Field operation")).toBeInTheDocument());
  },
};

/** Hiding an organisation default removes it from the project, and Add organisation defaults brings it back. */
export const ProjectHidesAndRestoresADefault: Story = {
  beforeEach: () => mockProject([DATA_FLOW, FIELD]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByDisplayValue("Data flow"));
    const row = canvas.getByDisplayValue("Data flow").closest("div")!.parentElement!;
    await userEvent.click(within(row).getByRole("button", { name: "Hide Workflow type in this project" }));
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Hide" }));
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith(`${PROJECT_BASE}/type-data-flow`));
    await waitFor(() => expect(canvas.queryByDisplayValue("Data flow")).not.toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "Add organisation defaults (1)" }));
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Add 1 default" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${PROJECT_BASE}/restore`, { org_type_ids: ["type-data-flow"] }));
    await waitFor(() => expect(canvas.getByDisplayValue("Data flow")).toBeInTheDocument());
  },
};

/** A type that a workflow or a kept version uses is not deleted; the message says to disable it. */
export const ProjectDeleteIsRefusedWhileInUse: Story = {
  beforeEach: () => mockProject([FIELD]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByDisplayValue("Field operation"));
    const row = canvas.getByDisplayValue("Field operation").closest("div")!.parentElement!;
    await userEvent.click(within(row).getByRole("button", { name: "Delete Workflow type" }));
    await waitFor(() => expect(canvas.getByText(/Disable it instead of deleting it/)).toBeInTheDocument());
  },
};

/** The organisation's own list, as an administrator edits it. */
export const OrganisationList: StoryObj<typeof OrgWorkflowTypesPanel> = {
  render: () => <OrgWorkflowTypesPanel orgId={ORG_ID} />,
  beforeEach: () => {
    let items: WorkflowTypeDefinition[] = [
      { id: "type-data-flow", organization_id: ORG_ID, name: "Data flow", sort_order: 0, is_active: true, definition: "How data moves." },
      { id: "type-user", organization_id: ORG_ID, name: "User interaction", sort_order: 1, is_active: true, definition: null },
    ];
    spyOn(api, "get").mockImplementation(async () => items);
    spyOn(api, "post").mockImplementation(async (_path: string, body?: unknown) => {
      const payload = body as { name: string; definition: string | null };
      const created = { id: "type-new", organization_id: ORG_ID, name: payload.name, sort_order: items.length, is_active: true, definition: payload.definition };
      items = [...items, created];
      return created;
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByDisplayValue("Data flow")).toBeInTheDocument());
    await expect(canvas.getAllByRole("textbox", { name: "Workflow type definition" }).length).toBeGreaterThan(0);
    const dialog = await openAddDialog(canvas, "Add Workflow type");
    await userEvent.type(dialog.getByRole("textbox", { name: "Name" }), "Approval flow");
    await userEvent.click(dialog.getByRole("button", { name: "Add" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(ORG_BASE, { name: "Approval flow", definition: null }));
    await waitFor(() => expect(canvas.getByDisplayValue("Approval flow")).toBeInTheDocument());
  },
};

/** An administrator renames an organisation type and switches another off; the edits go out as a PATCH, the verb of the route. */
export const OrganisationEditsATypeWithPatch: StoryObj<typeof OrgWorkflowTypesPanel> = {
  render: () => <OrgWorkflowTypesPanel orgId={ORG_ID} />,
  beforeEach: () => {
    let items: WorkflowTypeDefinition[] = [
      { id: "type-data-flow", organization_id: ORG_ID, name: "Data flow", sort_order: 0, is_active: true, definition: null },
      { id: "type-user", organization_id: ORG_ID, name: "User interaction", sort_order: 1, is_active: true, definition: null },
    ];
    spyOn(api, "get").mockImplementation(async () => items);
    spyOn(api, "put").mockRejectedValue(new ApiError(405, "Method Not Allowed"));
    spyOn(api, "patch").mockImplementation(async (path: string, body?: unknown) => {
      const id = path.split("/workflow-types/")[1];
      items = items.map((i) => (i.id === id ? { ...i, name: (body as { name?: string }).name ?? i.name, is_active: (body as { is_active?: boolean }).is_active ?? i.is_active } : i));
      return items.find((i) => i.id === id);
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByDisplayValue("Data flow")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("switch", { name: "Active: User interaction" }));
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith(`${ORG_BASE}/type-user`, { is_active: false }));
    const name = canvas.getByDisplayValue("Data flow");
    await userEvent.clear(name);
    await userEvent.type(name, "Data movement");
    await userEvent.click(canvas.getByRole("button", { name: "Rename" }));
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith(`${ORG_BASE}/type-data-flow`, expect.objectContaining({ name: "Data movement" })));
    await expect(api.put).not.toHaveBeenCalled();
  },
};

export const DarkTheme: Story = { ...ProjectList, globals: { theme: "dark" } };
