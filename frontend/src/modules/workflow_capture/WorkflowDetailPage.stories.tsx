import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { WorkflowDetailPage } from "./WorkflowDetailPage";
import { buildDetail, buildVersion, emptyGraph, fakeWorkflowApi, ORG_ID, PROJECT_ID, WORKFLOW_ID } from "./workflowFixtures";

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
    if (path.includes("/approval-separation/status/")) return { self_approved: false, needs_other_approver: false, restriction: null };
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
    await expect(canvas.getByRole("list", { name: /Lifecycle/ })).toHaveTextContent("Draft");
    await expect(canvas.queryByText("In review")).not.toBeInTheDocument();
    await expect(await canvas.findByText(/No versions are kept yet/)).toBeInTheDocument();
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
      capabilities: async () => ({ manage_workflows: false, approve_workflows: false, approval_required: false }),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("No files are attached.")).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: /Workflows/ })).toHaveAttribute("href", `/orgs/${ORG_ID}/resources/workflows`);
    await expect(canvas.queryByTitle("Attach a file")).not.toBeInTheDocument();
  },
};

/** An active workflow being revised says which content is shown and lets the viewer switch. */
export const PendingRevision: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedCards,
  args: {
    client: fakeWorkflowApi({
      get: fn(async (_scope, _id, view) => buildDetail({
        has_pending_revision: true, revision: { active_version_no: 4, showing: view ?? "draft" },
      })),
      versions: async () => [buildVersion({ version_no: 4, is_active: true })],
    }),
  },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText(/Version 4 stays in use until the revision is activated/)).toBeInTheDocument();
    await expect(canvas.getByText("Revision pending")).toBeInTheDocument();
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Content shown" }), "active");
    await waitFor(() => expect(args.client?.get).toHaveBeenLastCalledWith(expect.anything(), WORKFLOW_ID, "active"));
    await expect(await canvas.findByText(/Showing version 4, which is in use/)).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Workflow actions" }));
    await expect(within(document.body).getByRole("menuitem", { name: "Discard revision" })).toBeInTheDocument();
  },
};

/** Where approval is required the track shows In review, and Promote submits the workflow with a comment. */
export const SubmittingForReview: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedCards,
  args: {
    client: fakeWorkflowApi({
      get: async () => buildDetail({ approval_required: true, allowed_next_statuses: ["in_review", "archived"] }),
    }),
  },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Workflow actions" }));
    await userEvent.click(within(document.body).getByRole("menuitem", { name: "Promote to In review" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Submit this workflow for review?" }));
    await userEvent.type(dialog.getByRole("textbox", { name: "Comment" }), "Ready to be read");
    await userEvent.click(dialog.getByRole("button", { name: "Submit" }));
    await waitFor(() => expect(args.client?.transition).toHaveBeenCalledWith(
      expect.anything(), WORKFLOW_ID, "in_review", 1, "Ready to be read",
    ));
  },
};

/** Returning another person's submission needs a comment. */
export const ReturningNeedsAComment: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedCards,
  args: {
    client: fakeWorkflowApi({
      get: async () => buildDetail({
        status: "in_review", approval_required: true, allowed_next_statuses: ["active", "draft"], return_needs_comment: true,
      }),
    }),
  },
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Workflow actions" }));
    await userEvent.click(within(document.body).getByRole("menuitem", { name: "Return to draft" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Return this workflow to draft?" }));
    await expect(dialog.getByRole("button", { name: "Return to draft" })).toBeDisabled();
    await userEvent.type(dialog.getByRole("textbox", { name: "Comment" }), "Name the second step");
    await expect(dialog.getByRole("button", { name: "Return to draft" })).toBeEnabled();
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
