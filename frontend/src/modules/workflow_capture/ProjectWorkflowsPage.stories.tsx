import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { openListMenu } from "../../testing/listActionsMenu";
import { buildRecordColumns } from "../../testing/recordTablesFixtures";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { ProjectWorkflowsPage } from "./ProjectWorkflowsPage";
import type { Workflow } from "./types";
import { PROJECT_ID, WORKFLOWS } from "./workflowFixtures";

function mockApis(workflows: Workflow[] = WORKFLOWS) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/modules/workflow_capture/capabilities")) {
      return { manage_workflows: true, manage_steps: true, approve_workflows: false, approval_required: false };
    }
    if (path.endsWith("/records/workflow/columns")) return buildRecordColumns({ label: "Workflows" });
    if (path.split("?")[0].endsWith("/modules/workflow_capture/workflows")) return workflows;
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
    await expect(within(table).getByText("Field team")).toBeInTheDocument();
    const menu = await openListMenu(canvas);
    await expect(menu.getByRole("menuitem", { name: /Download shown items/ })).toBeInTheDocument();
    await expect(menu.getByRole("menuitem", { name: /Import from CSV/ })).toBeInTheDocument();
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
        return { manage_workflows: false, manage_steps: false, approve_workflows: false, approval_required: false };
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

export const FilterByPerspective: Story = {
  beforeEach: () => mockApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Workflows" });
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Perspective" }), "proposed");
    await waitFor(() => expect(api.get).toHaveBeenCalledWith(expect.stringContaining("perspective=proposed")));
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
