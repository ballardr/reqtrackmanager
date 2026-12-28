import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { openListMenu } from "../../testing/listActionsMenu";
import { buildRecordColumns } from "../../testing/recordTablesFixtures";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { ProjectWorkflowsPage } from "./ProjectWorkflowsPage";
import type { Workflow } from "./types";
import { expectTilesShowTheRows } from "../../testing/tileView";
import { buildVersion, buildWorkflow, PROJECT_ID, TYPE_OPTIONS, WORKFLOWS } from "./workflowFixtures";

function mockApis(workflows: Workflow[] = WORKFLOWS) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/modules/workflow_capture/capabilities")) {
      return { manage_workflows: true, manage_steps: true, approve_workflows: false };
    }
    if (path.endsWith("/workflow-types")) return TYPE_OPTIONS;
    if (path.endsWith("/records/workflow/columns")) return buildRecordColumns({ label: "Workflows" });
    if (path.split("?")[0].endsWith("/modules/workflow_capture/workflows")) {
      const wanted = new URLSearchParams(path.split("?")[1] ?? "").getAll("type");
      return wanted.length === 0 ? workflows : workflows.filter((w) => wanted.includes(w.workflow_type_name ?? ""));
    }
    if (path.endsWith("/workflows/workflow-2/versions")) {
      return [buildVersion({ id: "version-2", version_no: 2, event: "approved", is_served: true }), buildVersion({ id: "version-1", version_no: 1, event: "submitted" })];
    }
    throw new Error(`Unmocked GET: ${path}`);
  });
}

/** The project's workflow list and its Add control. */
const meta: Meta<typeof ProjectWorkflowsPage> = {
  title: "Modules/WorkflowCapture/ProjectWorkflowsPage",
  component: ProjectWorkflowsPage,
  decorators: [
    withStatefulAuth(buildUser()),
    withRouter(`/projects/${PROJECT_ID}/modules/workflow_capture`, "/projects/:projectId/modules/workflow_capture"),
    withToast(),
  ],
};
export default meta;

type Story = StoryObj<typeof ProjectWorkflowsPage>;

export const ListsWorkflowsWithExportAndImport: Story = {
  beforeEach: () => mockApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = await canvas.findByRole("table", { name: "Workflows" });
    await expect(within(table).getByRole("link", { name: "WFL-001" })).toHaveAttribute(
      "href", `/projects/${PROJECT_ID}/modules/workflow_capture/workflow-1`,
    );
    await expect(within(table).getAllByText("Field team").length).toBeGreaterThan(0);
    const menu = await openListMenu(canvas);
    await expect(menu.getByRole("menuitem", { name: /Download shown items/ })).toBeInTheDocument();
    await expect(menu.getByRole("menuitem", { name: /Import from CSV/ })).toBeInTheDocument();
  },
};

/** The rows as tiles, and back. */
export const RowsAsTiles: Story = {
  ...ListsWorkflowsWithExportAndImport,
  play: async ({ canvasElement }) => expectTilesShowTheRows(canvasElement, "Workflows"),
};

/** A workflow with kept versions opens them under its row; each links to the workflow at that version. Steps is off by default. */
export const AWorkflowOpensItsVersionsInPlace: Story = {
  beforeEach: () => mockApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = await canvas.findByRole("table", { name: "Workflows" });
    await expect(within(table).queryByRole("columnheader", { name: "Steps" })).not.toBeInTheDocument();
    await expect(within(table).queryByRole("columnheader", { name: /Perspective/ })).not.toBeInTheDocument();
    await expect(within(table).getAllByRole("button", { name: /kept versions? of/ })).toHaveLength(1);
    await userEvent.click(within(table).getByRole("button", { name: "Show the 2 kept versions of WFL-002" }));
    const list = await within(table).findByRole("list", { name: "Versions of WFL-002" });
    const base = `/projects/${PROJECT_ID}/modules/workflow_capture/workflow-2`;
    const links = within(list).getAllByRole("link");
    await expect(links.map((link) => link.getAttribute("href"))).toEqual([`${base}?version=version-2`, `${base}?version=version-1`]);
    // The panel starts under the Title column, where the chevron is, so its branches hang from the chevron.
    const chevron = within(table).getByRole("button", { name: /kept versions? of WFL-002/ }).getBoundingClientRect();
    await expect(Math.abs(list.getBoundingClientRect().left - chevron.left)).toBeLessThan(2);
  },
};

/** A workflow with an Approved version in use and a pending revision reads Approved, with the revision's stage beside it. */
export const ARevisionReadsApprovedWithItsStage: Story = {
  beforeEach: () => mockApis([
    buildWorkflow({ id: "workflow-3", unique_code: "WFL-003", title: "Revised draft", status: "draft", has_pending_revision: true }),
    buildWorkflow({ id: "workflow-4", unique_code: "WFL-004", title: "Revised under review", status: "under_review", has_pending_revision: true }),
    buildWorkflow({ id: "workflow-5", unique_code: "WFL-005", title: "Plain draft", status: "draft" }),
  ]),
  play: async ({ canvasElement }) => {
    const table = within(await within(canvasElement).findByRole("table", { name: "Workflows" }));
    const row = (code: string) => within(table.getByRole("link", { name: code }).closest("tr") as HTMLElement);
    await expect(row("WFL-003").getByText("Approved")).toBeInTheDocument();
    await expect(row("WFL-003").getByText("Draft revision")).toBeInTheDocument();
    await expect(row("WFL-003").queryByText("Draft")).not.toBeInTheDocument();
    await expect(row("WFL-004").getByText("Approved")).toBeInTheDocument();
    await expect(row("WFL-004").getByText("Revision under review")).toBeInTheDocument();
    await expect(row("WFL-005").getByText("Draft")).toBeInTheDocument();
    await expect(row("WFL-005").queryByText("Approved")).not.toBeInTheDocument();
  },
};

/** An author imports a BPMN 2.0 file from the list's actions menu; the file is read before anything is created. */
export const AnAuthorImportsABpmnFile: Story = {
  beforeEach: () => mockApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Workflows" });
    const menu = await openListMenu(canvas);
    await userEvent.click(menu.getByRole("menuitem", { name: "Import BPMN file" }));
    await expect(await within(document.body).findByRole("dialog", { name: "Import BPMN file" })).toBeInTheDocument();
  },
};

/** A reader is offered no BPMN import. */
export const AReaderHasNoBpmnImport: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/modules/workflow_capture/capabilities")) {
        return { manage_workflows: false, manage_steps: false, approve_workflows: false };
      }
      if (path.endsWith("/records/workflow/columns")) return buildRecordColumns({ label: "Workflows" });
      if (path.split("?")[0].endsWith("/modules/workflow_capture/workflows")) return WORKFLOWS;
      throw new Error(`Unmocked GET: ${path}`);
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Workflows" });
    const menu = await openListMenu(canvas);
    await expect(menu.queryByRole("menuitem", { name: "Import BPMN file" })).not.toBeInTheDocument();
  },
};

export const AnAuthorOpensTheCreateForm: Story = {
  beforeEach: () => mockApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "New workflow" }));
    await expect(await within(document.body).findByRole("dialog", { name: "New workflow" })).toBeInTheDocument();
  },
};

export const Empty: Story = {
  beforeEach: () => mockApis([]),
  play: async ({ canvasElement }) => {
    await expect(
      await within(canvasElement).findByText(/No workflows recorded for this project yet/),
    ).toBeInTheDocument();
  },
};

/** The Type column names each workflow's type and says None for one with no type. */
export const ListsTheTypeOfEachWorkflow: Story = {
  beforeEach: () => mockApis([...WORKFLOWS, buildWorkflow({ id: "workflow-9", unique_code: "WFL-009", title: "Untyped", workflow_type_id: null, workflow_type_name: null, workflow_type_definition: null })]),
  play: async ({ canvasElement }) => {
    const table = within(await within(canvasElement).findByRole("table", { name: "Workflows" }));
    await expect(table.getByRole("columnheader", { name: /Type/ })).toBeInTheDocument();
    await expect(table.getByText("Data flow")).toBeInTheDocument();
    await expect(table.getByText("User interaction")).toBeInTheDocument();
    await expect(table.getByText("None")).toBeInTheDocument();
  },
};

/** Ticking a type in the filter asks the server for the workflows of that type only. */
export const FilteringByType: Story = {
  beforeEach: () => mockApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Workflows" });
    await canvas.findByRole("table", { name: "Workflows" });
    const trigger = (await canvas.findAllByRole("button", { name: /Type/ })).find((b) => b.hasAttribute("aria-haspopup"));
    await userEvent.click(trigger!);
    await userEvent.click(await within(document.body).findByRole("checkbox", { name: "User interaction" }));
    await waitFor(() => expect(api.get).toHaveBeenCalledWith(expect.stringContaining("type=User+interaction")));
    const table = within(await canvas.findByRole("table", { name: "Workflows" }));
    await waitFor(() => expect(table.queryByText("WFL-001")).not.toBeInTheDocument());
    await expect(table.getByText("WFL-002")).toBeInTheDocument();
  },
};
