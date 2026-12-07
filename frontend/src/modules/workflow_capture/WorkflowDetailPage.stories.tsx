import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, within } from "storybook/test";

import { api } from "../../api/client";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { WorkflowDetailPage } from "./WorkflowDetailPage";
import { buildDetail, emptyGraph, fakeWorkflowApi, ORG_ID, PROJECT_ID, WORKFLOW_ID } from "./workflowFixtures";

/** A routed page: the route's parameters choose the project's or the organisation's workflow. */
const PROJECT_ROUTE = withRouter(
  `/projects/${PROJECT_ID}/modules/workflow_capture/${WORKFLOW_ID}`, "/projects/:projectId/modules/workflow_capture/:workflowId",
);
const ORG_ROUTE = withRouter(
  `/orgs/${ORG_ID}/modules/workflow_capture/workflows/${WORKFLOW_ID}`,
  "/orgs/:organizationId/modules/workflow_capture/workflows/:workflowId",
);

/** The shared cards of a project page (links, history, tags, comments) read the live client; each is given nothing. */
function mockSharedCards() {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.includes("/link-graph")) return emptyGraph();
    if (path.includes("/comments/anchored")) return [];
    if (path.includes("/comments")) return { comments: [], pins: [] };
    if (path.endsWith(`/projects/${PROJECT_ID}`)) return { id: PROJECT_ID, organization_id: ORG_ID };
    throw new Error(`Unmocked GET: ${path}`);
  });
}

const meta: Meta<typeof WorkflowDetailPage> = {
  title: "Modules/WorkflowCapture/WorkflowDetailPage",
  component: WorkflowDetailPage,
  decorators: [withStatefulAuth(buildUser()), withToast()],
};
export default meta;

type Story = StoryObj<typeof WorkflowDetailPage>;

export const ProjectWorkflow: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedCards,
  args: {
    client: fakeWorkflowApi({
      get: async () => buildDetail({
        derived_from: { id: "w-0", locked: true, unique_code: null, title: null, project_id: null, organization_id: null },
      }),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("heading", { level: 1, name: /Inspect a wind turbine/ })).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: /Workflows/ })).toHaveAttribute(
      "href", `/projects/${PROJECT_ID}/modules/workflow_capture`,
    );
    await expect(canvas.getByText("Draft")).toBeVisible();
    await expect(canvas.getByText("Current")).toBeVisible();
    await expect(canvas.getByText("2 steps in 1 diagram.")).toBeInTheDocument();
    await expect(canvas.getByText("A workflow that is not available to you")).toBeInTheDocument();
    await expect(canvas.getByRole("table", { name: "Steps of Outline" })).toBeInTheDocument();
    await expect(canvas.getByTitle("Attach a file")).toBeInTheDocument();
  },
};

export const OrganisationWorkflowReadOnly: Story = {
  decorators: [ORG_ROUTE],
  args: {
    client: fakeWorkflowApi({
      get: async () => buildDetail({ project_id: null, organization_id: ORG_ID }),
      capabilities: async () => ({ manage_workflows: false }),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("No files are attached.")).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: /Workflows/ })).toHaveAttribute("href", `/orgs/${ORG_ID}/resources/workflows`);
    await expect(canvas.queryByTitle("Attach a file")).not.toBeInTheDocument();
  },
};

/** A record that cannot be read shows the server's message, never an endless spinner. */
export const NotFound: Story = {
  decorators: [ORG_ROUTE],
  args: { client: fakeWorkflowApi({ get: async () => { throw new Error("Workflow not found."); } }) },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("Workflow not found.")).toBeInTheDocument();
  },
};
