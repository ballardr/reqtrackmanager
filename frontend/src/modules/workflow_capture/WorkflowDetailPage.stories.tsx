import type { Decorator, Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { Link, MemoryRouter, Route, Routes } from "react-router-dom";

import { ApiError } from "../../api/client";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { requiredCaptions } from "../../testing/requiredMarkers";
import { STRESS_TEXT } from "../../testing/stressFixtures";
import { clearRememberedTabs, readRememberedTab, writeRememberedTab } from "./rememberedTab";
import type { ViewKind } from "./types";
import { WorkflowDetailPage } from "./WorkflowDetailPage";
import {
  buildContent, buildDetail, buildPublishPreview, buildVersion, buildVersionDetail, fakeWorkflowApi, mockSharedReads, ORG_ID, PROJECT_ID,
  USED_BY, WORKFLOW_ID,
} from "./workflowFixtures";

/** The names of the tabs that choose a view of the steps (the page also has Details and Configuration). */
const views = (canvas: { getAllByRole: (role: string) => HTMLElement[] }) => canvas.getAllByRole("tab")
  .map((tab) => tab.textContent ?? "").filter((name) => ["Outline", "BPMN", "Service blueprint"].includes(name));

/** A routed page: the route's parameters choose the project's or the organisation's workflow. */
const PROJECT_ROUTE = withRouter(
  `/projects/${PROJECT_ID}/modules/workflow_capture/${WORKFLOW_ID}`, "/projects/:projectId/modules/workflow_capture/:workflowId",
);
/** The project route with the list it returns to after a deletion. */
const PROJECT_ROUTE_WITH_LIST: Decorator = (Story) => (
  <MemoryRouter initialEntries={[`/projects/${PROJECT_ID}/modules/workflow_capture/${WORKFLOW_ID}`]}>
    <Routes>
      <Route path="/projects/:projectId/modules/workflow_capture/:workflowId" element={<Story />} />
      <Route path="/projects/:projectId/modules/workflow_capture" element={<p>The list of workflows.</p>} />
    </Routes>
  </MemoryRouter>
);
/** The project route with a link to another workflow, which the page shows in place of the first. */
const PROJECT_ROUTE_WITH_NEIGHBOUR: Decorator = (Story) => (
  <MemoryRouter initialEntries={[`/projects/${PROJECT_ID}/modules/workflow_capture/${WORKFLOW_ID}`]}>
    <Link to={`/projects/${PROJECT_ID}/modules/workflow_capture/workflow-2`}>Open the other workflow</Link>
    <Routes>
      <Route path="/projects/:projectId/modules/workflow_capture/:workflowId" element={<Story />} />
    </Routes>
  </MemoryRouter>
);
/** The project route opened on the Outline tab, where the steps are edited. */
const OUTLINE_ROUTE = withRouter(
  `/projects/${PROJECT_ID}/modules/workflow_capture/${WORKFLOW_ID}?tab=outline`, "/projects/:projectId/modules/workflow_capture/:workflowId",
);
const ORG_ROUTE = withRouter(
  `/orgs/${ORG_ID}/modules/workflow_capture/workflows/${WORKFLOW_ID}`,
  "/orgs/:organizationId/modules/workflow_capture/workflows/:workflowId",
);

/** A workflow's page: its details, lifecycle, outline editor and versions. */
const meta: Meta<typeof WorkflowDetailPage> = {
  title: "Modules/WorkflowCapture/WorkflowDetailPage",
  component: WorkflowDetailPage,
  decorators: [withStatefulAuth(buildUser({ id: "user-1" })), withToast()],
  beforeEach: clearRememberedTabs,
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof WorkflowDetailPage>;

export const ProjectWorkflow: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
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
    await expect(canvas.getByRole("list", { name: /Lifecycle/ })).toHaveTextContent("In review");
    await expect(canvas.getByRole("list", { name: /Lifecycle/ })).toHaveTextContent("Approved");
    await expect(canvas.getByText("Current")).toBeVisible();
    await expect(canvas.getAllByRole("tab").map((tab) => tab.textContent).slice(0, 5)).toEqual([
      "Details", "Outline", "BPMN", "Service blueprint", "Configuration",
    ]);
    await expect(canvas.getByRole("tab", { name: "Details", selected: true })).toBeInTheDocument();
    await expect(canvas.getByText("A workflow that is not available to you")).toBeInTheDocument();
    await expect(canvas.queryByRole("table", { name: "Steps" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("tab", { name: "Outline" }));
    await expect(canvas.getByRole("table", { name: "Steps" })).toBeInTheDocument();
    await expect(canvas.getByTitle("Attach a file")).toBeInTheDocument();
  },
};

export const OrganisationWorkflowReadOnly: Story = {
  decorators: [ORG_ROUTE],
  args: {
    client: fakeWorkflowApi({
      get: async () => buildDetail({ project_id: null, organization_id: ORG_ID }),
      capabilities: async () => ({
        manage_workflows: false, manage_steps: false, approve_workflows: false, publish_workflows: false,
      }),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("No files are attached.")).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: /Workflows/ })).toHaveAttribute("href", `/orgs/${ORG_ID}/resources/workflows`);
    await expect(canvas.queryByTitle("Attach a file")).not.toBeInTheDocument();
  },
};

/** An approved workflow being revised says which content is shown; the versions popover switches it and discards the revision. */
export const PendingRevision: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: {
    client: fakeWorkflowApi({
      get: fn(async (_scope, _id, view) => buildDetail({
        has_pending_revision: true, revision: { approved_version_no: 4, showing: view ?? "draft" },
      })),
      versions: async () => [buildVersion({ version_no: 4, is_served: true })],
    }),
  },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Revision pending")).toBeInTheDocument();
    await expect(canvas.queryByText(/Showing version 4/)).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: /all versions$/ }));
    await userEvent.selectOptions(await within(document.body).findByRole("combobox", { name: "Content shown" }), "approved");
    await waitFor(() => expect(args.client?.get).toHaveBeenLastCalledWith(expect.anything(), WORKFLOW_ID, "approved"));
    await expect(await canvas.findByText("Showing version 4")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Workflow actions" }));
    await expect(within(document.body).getByRole("menuitem", { name: "Discard revision" })).toBeInTheDocument();
  },
};

/** The track shows In review, and Promote submits the workflow with a comment. */
export const SubmittingForReview: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: {
    client: fakeWorkflowApi({
      get: async () => buildDetail({ allowed_next_statuses: ["in_review", "archived"] }),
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

/** A change during an unguarded review is approved as changed; nothing marks it. */
export const InReviewCanBeChanged: Story = {
  decorators: [OUTLINE_ROUTE],
  beforeEach: mockSharedReads,
  args: {
    client: fakeWorkflowApi({
      get: async () => buildDetail({ status: "in_review", allowed_next_statuses: ["approved", "draft"] }),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText(/it is approved as changed/)).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "New step" })).toBeInTheDocument();
    await expect(canvas.queryByText("Changed since submission")).not.toBeInTheDocument();
  },
};

/** With the review guard, a workflow changed during its review says so, and the notice says who may not approve. */
export const GuardedReviewShowsAChange: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: {
    client: fakeWorkflowApi({
      get: async () => buildDetail({
        status: "in_review", allowed_next_statuses: ["approved", "draft"],
        review_guarded: true, changed_since_submission: true,
      }),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Changed since submission")).toBeInTheDocument();
    await expect(canvas.getByText(/whoever changes it cannot approve it/)).toBeInTheDocument();
  },
};

/** Returning another person's submission needs a comment. */
export const ReturningNeedsAComment: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: {
    client: fakeWorkflowApi({
      get: async () => buildDetail({
        status: "in_review", allowed_next_statuses: ["approved", "draft"], return_needs_comment: true,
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

/** An author edits the workflow's fields; the save quotes the version it was read at. */
export const EditingTheWorkflow: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: { client: fakeWorkflowApi({ update: fn(async () => buildDetail()) }) },
  play: async ({ args, canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Edit" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Edit WFL-001" }));
    const title = dialog.getByRole("textbox", { name: "Workflow title" });
    await userEvent.clear(title);
    await userEvent.type(title, "Inspect a tower");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(args.client?.update).toHaveBeenCalledWith(
      expect.anything(), WORKFLOW_ID, 1, expect.objectContaining({ title: "Inspect a tower" }),
    ));
  },
};

/** A draft is deleted from the actions menu; steps with links are named before they are lost. */
export const DeletingADraftWithLinkedSteps: Story = {
  decorators: [PROJECT_ROUTE_WITH_LIST],
  beforeEach: mockSharedReads,
  args: {
    client: fakeWorkflowApi({
      remove: fn(async (_scope, _id, deleteLinks) => {
        if (!deleteLinks) {
          throw new ApiError(409, "Steps in use", { code: "steps_in_use", message: "Steps in use", steps: ["STP-002"] });
        }
      }),
    }),
  },
  play: async ({ args, canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Workflow actions" }));
    await userEvent.click(within(document.body).getByRole("menuitem", { name: "Delete workflow" }));
    const body = within(document.body);
    await userEvent.click(within(await body.findByRole("dialog")).getByRole("button", { name: "Delete workflow" }));
    await expect(await body.findByText(/These steps have links or comments: STP-002/)).toBeInTheDocument();
    await userEvent.click(body.getByRole("button", { name: "Delete and remove links" }));
    await waitFor(() => expect(args.client?.remove).toHaveBeenLastCalledWith(expect.anything(), WORKFLOW_ID, true));
    await expect(await within(canvasElement).findByText("The list of workflows.")).toBeInTheDocument();
  },
};

/** A view the workflow hides has no tab; the others stay, and an address names the one shown. */
export const HiddenViewsHaveNoTab: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: {
    client: fakeWorkflowApi({
      get: async () => buildDetail({ hidden_views: ["blueprint"], content: buildContent({ hidden_views: ["blueprint"] }) }),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("heading", { level: 1, name: /Inspect a wind turbine/ });
    await expect(views(canvas)).toEqual(["Outline", "BPMN"]);
    await userEvent.click(canvas.getByRole("tab", { name: "BPMN" }));
    await expect(await canvas.findByRole("tabpanel", { name: "BPMN" })).toBeInTheDocument();
    await expect(canvas.queryByRole("table", { name: "Steps" })).not.toBeInTheDocument();
  },
};

/** Clearing a view's box in the Configuration tab removes its tab at once, without a save, and a view can be shown again. */
export const ChoosingViewsTakesEffectAtOnce: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: {
    client: (() => {
      let stored: ViewKind[] = [];
      return fakeWorkflowApi({
        capabilities: async () => ({
          manage_workflows: true, manage_steps: true, approve_workflows: false, publish_workflows: false,
        }),
        get: async () => buildDetail({ hidden_views: stored, content: buildContent({ hidden_views: stored }) }),
        setViews: async (_scope, _workflow, hidden) => {
          stored = hidden;
          return buildDetail({ hidden_views: hidden, content: buildContent({ hidden_views: hidden }) });
        },
      });
    })(),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("heading", { level: 1, name: /Inspect a wind turbine/ });
    await expect(views(canvas)).toEqual(["Outline", "BPMN", "Service blueprint"]);
    await userEvent.click(canvas.getByRole("tab", { name: "Configuration" }));
    await userEvent.click(await canvas.findByRole("checkbox", { name: "Show the BPMN view" }));
    await waitFor(() => expect(views(canvas)).toEqual(["Outline", "Service blueprint"]));
    await userEvent.click(canvas.getByRole("checkbox", { name: "Show the BPMN view" }));
    await waitFor(() => expect(views(canvas)).toEqual(["Outline", "BPMN", "Service blueprint"]));
  },
};

/** Moving to another workflow shows that workflow with a fresh editor: the first one's edits and save status do not carry over. */
export const MovingToAnotherWorkflowStartsClean: Story = {
  decorators: [PROJECT_ROUTE_WITH_NEIGHBOUR],
  beforeEach: mockSharedReads,
  args: {
    autoSaveDelayMs: 600_000,
    client: fakeWorkflowApi({
      capabilities: async () => ({
        manage_workflows: true, manage_steps: true, approve_workflows: false, publish_workflows: false,
      }),
      get: async (_scope, id) => (id === "workflow-2"
        ? buildDetail({ id, unique_code: "WFL-002", title: "Check the aircraft", content: buildContent({ workflow_id: id }) })
        : buildDetail()),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("heading", { level: 1, name: /Inspect a wind turbine/ });
    await userEvent.click(canvas.getByRole("tab", { name: "Outline" }));
    await userEvent.click(await canvas.findByRole("button", { name: "New step" }));
    const dialog = await within(document.body).findByRole("dialog", { name: "New step" });
    await userEvent.type(within(dialog).getByRole("textbox", { name: /^Name/ }), "Land the drone{Tab}");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    const status = await canvas.findByRole("status", { name: "Save status" });
    await waitFor(() => expect(status).toHaveTextContent("Saving…"));

    await userEvent.click(canvas.getByRole("link", { name: "Open the other workflow" }));
    await canvas.findByRole("heading", { level: 1, name: /Check the aircraft/ });
    await expect(canvas.getByRole("status", { name: "Save status" })).toHaveTextContent("No unsaved changes");
  },
};

/** One edited content serves every tab: a step added in the outline is stored by the page's one Save. */
export const OneSaveStoresTheEditsOfEveryTab: Story = {
  decorators: [OUTLINE_ROUTE],
  beforeEach: mockSharedReads,
  args: {
    client: fakeWorkflowApi({
      capabilities: async () => ({
        manage_workflows: true, manage_steps: true, approve_workflows: false, publish_workflows: false,
      }),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const save = await canvas.findByRole("button", { name: "Save" });
    await expect(save).toBeDisabled();
    await userEvent.click(await canvas.findByRole("button", { name: "New step" }));
    const form = within(await within(document.body).findByRole("dialog", { name: "New step" }));
    await userEvent.type(form.getByRole("textbox", { name: /^Name/ }), "Land");
    await userEvent.tab();
    await userEvent.click(form.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(save).toBeEnabled());
    await userEvent.click(canvas.getByRole("tab", { name: "BPMN" }));
    await expect(canvas.getByRole("button", { name: "Save" })).toBeEnabled();
    await userEvent.click(canvas.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(canvas.getByRole("button", { name: "Save" })).toBeDisabled());
  },
};

/** The approved version shown during a revision is read-only. */
export const ApprovedVersionIsNotEdited: Story = {
  decorators: [OUTLINE_ROUTE],
  beforeEach: mockSharedReads,
  args: {
    client: fakeWorkflowApi({
      get: async () => buildDetail({ has_pending_revision: true, revision: { approved_version_no: 4, showing: "approved" } }),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText(/Showing version 4/)).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "New step" })).not.toBeInTheDocument();
  },
};

/** An approved workflow is read-only with one action, Start revision, which asks first and then starts it. */
export const ApprovedWorkflowIsReadOnly: Story = {
  decorators: [OUTLINE_ROUTE],
  beforeEach: mockSharedReads,
  args: { client: fakeWorkflowApi({ get: async () => buildDetail({ status: "approved", allowed_next_statuses: ["draft", "archived"] }) }) },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const notice = await canvas.findByRole("note", { name: "Approved workflow" });
    await expect(notice).toHaveTextContent("Start a revision to change it");
    await expect(canvas.queryByRole("button", { name: "New step" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
    await userEvent.click(within(notice).getByRole("button", { name: "Start revision" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Start a revision?" }));
    await userEvent.click(dialog.getByRole("button", { name: "Start revision" }));
    await waitFor(() => expect(args.client?.startRevision).toHaveBeenCalledWith(expect.anything(), WORKFLOW_ID, 1));
  },
};

/** A viewer who may not change the workflow reads the same notice without the action. */
export const ApprovedWorkflowForAReader: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: {
    client: fakeWorkflowApi({
      get: async () => buildDetail({ status: "approved", allowed_next_statuses: ["draft", "archived"] }),
      capabilities: async () => ({ manage_workflows: false, manage_steps: false, approve_workflows: false, publish_workflows: false }),
    }),
  },
  play: async ({ canvasElement }) => {
    const notice = await within(canvasElement).findByRole("note", { name: "Approved workflow" });
    await expect(within(notice).queryByRole("button", { name: "Start revision" })).not.toBeInTheDocument();
  },
};

/** One error and one warning, each about a step. */
const REFUSED = {
  error_count: 1,
  warning_count: 1,
  problems: [
    {
      severity: "error" as const, code: "no_failure_path", step_id: "step-2", step_code: "STP-002",
      message: '"Fly the pattern" has no failure path, and the workflow has no default failure mode.',
    },
    {
      severity: "warning" as const, code: "unlabelled_branch", step_id: null, step_code: null,
      message: '"Weather suitable?" has outgoing connections with no label.',
    },
  ],
};

/** The Flow check button opens the list; Check workflow lists what the check found, and each problem of a step opens that step. */
export const CheckingTheWorkflow: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: { client: fakeWorkflowApi({ check: fn(async () => REFUSED) }) },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.click(await canvas.findByRole("button", { name: "Flow check: not checked" }));
    await expect(await body.findByText("Not checked.")).toBeInTheDocument();
    await userEvent.click(body.getByRole("button", { name: "Check workflow" }));
    const found = within(await body.findByRole("group", { name: "Problems found" }));
    await expect(found.getAllByRole("listitem")).toHaveLength(2);
    await expect(found.getByText("1 error")).toBeInTheDocument();
    await expect(found.getByText("1 warning")).toBeInTheDocument();
    await expect(args.client?.check).toHaveBeenCalledWith(expect.anything(), WORKFLOW_ID, undefined);
    await expect(canvas.queryByText("No longer valid")).not.toBeInTheDocument();
    await userEvent.click(found.getByRole("button", { name: /STP-002/ }));
    const panel = await body.findByRole("dialog", { name: /Step .*STP-002/ });
    await expect(panel).toHaveTextContent("Step STP-002");
    // The list closes when a step is chosen, and the button now carries the count.
    await expect(body.queryByRole("group", { name: "Problems found" })).not.toBeInTheDocument();
    // Closed so that the page, not the page behind a modal panel, is what the accessibility check reads.
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(panel).not.toBeInTheDocument());
    await expect(canvas.getByRole("button", { name: "Flow check: 1 error and 1 warning" })).toBeInTheDocument();
  },
};

/** A refused submission shows what stopped it, and the workflow stays as it was. */
export const SubmissionRefusedByTheFlowCheck: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: {
    client: fakeWorkflowApi({
      get: fn(async () => buildDetail()),
      transition: fn(async () => {
        throw new ApiError(409, "The workflow cannot be submitted yet.", { code: "workflow_invalid", ...REFUSED });
      }),
    }),
  },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.click(await canvas.findByRole("button", { name: "Workflow actions" }));
    await userEvent.click(body.getByRole("menuitem", { name: "Promote to In review" }));
    const dialog = within(await body.findByRole("dialog", { name: "Submit this workflow for review?" }));
    await userEvent.click(dialog.getByRole("button", { name: "Submit" }));
    // The refusal opens the list, so what stopped the move is in sight without another click.
    await expect(await within(document.body).findByRole("group", { name: "Problems found" })).toHaveTextContent("has no failure path");
    await expect(args.client?.get).toHaveBeenCalledTimes(1);
    await userEvent.keyboard("{Escape}");
  },
};

/** An approved workflow that the rules refuse says so beside its title. */
export const ApprovedWorkflowNoLongerValid: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: {
    client: fakeWorkflowApi({ get: async () => buildDetail({ status: "approved" }), check: async () => REFUSED }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("No longer valid")).toBeVisible();
    await expect(await canvas.findByRole("button", { name: "Flow check: 1 error and 1 warning" })).toBeInTheDocument();
  },
};

/** The default failure mode and the step that handles it, with a step name too long for one line. */
export const DefaultFailureMode: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: {
    client: fakeWorkflowApi({
      get: async () => {
        const content = buildContent();
        content.steps[1] = { ...content.steps[1], name: `${STRESS_TEXT.name} ${STRESS_TEXT.word}` };
        return buildDetail({
          content, default_failure_description: "Stop and **report** to the site lead.",
          default_failure_step_id: "step-2",
        });
      },
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect((await canvas.findAllByText("Default failure mode"))[0]).toBeInTheDocument();
    await expect(canvas.getByText("report")).toBeInTheDocument();
    await expect(canvas.getByText("Failure handled by")).toBeInTheDocument();
    await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(document.documentElement.clientWidth);
    await userEvent.click(canvas.getByRole("button", { name: "Edit" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Edit WFL-001" }));
    await expect(dialog.getByRole("combobox", { name: "Failure handled by" })).toHaveValue("step-2");
    await userEvent.clear(dialog.getByRole("textbox", { name: "Default failure mode" }));
    await expect(dialog.getByRole("combobox", { name: "Failure handled by" })).toBeDisabled();
  },
};

/** Opened from a caller, the page leads back to it; an address naming anything else offers no way back. */
export const OpenedFromACaller: Story = {
  decorators: [withRouter(
    `/projects/${PROJECT_ID}/modules/workflow_capture/${WORKFLOW_ID}?tab=outline&from=workflow-2`,
    "/projects/:projectId/modules/workflow_capture/:workflowId",
  )],
  beforeEach: mockSharedReads,
  args: { client: fakeWorkflowApi({ get: async () => buildDetail({ content: buildContent({ used_by: USED_BY }) }) }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("link", { name: /Return to .*Check the aircraft/ })).toHaveAttribute(
      "href", `/projects/${PROJECT_ID}/modules/workflow_capture/workflow-2`,
    );
  },
};

/** A project's workflow is published after a preview, with a choice for each call the copy cannot keep. */
export const PublishesToTheOrganisation: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: {
    client: fakeWorkflowApi({
      capabilities: async () => ({
        manage_workflows: true, manage_steps: true, approve_workflows: false,
        publish_workflows: true,
      }),
      get: async () => buildDetail({
        published_copies: [{
          id: "org-workflow-1", locked: false, unique_code: "WFL-100", title: "Inspect a turbine", project_id: null,
          organization_id: ORG_ID,
        }],
      }),
    }),
  },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await expect(await canvas.findByRole("link", { name: /Inspect a turbine/ })).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Workflow actions" }));
    await userEvent.click(body.getByRole("menuitem", { name: "Publish to organisation" }));
    const dialog = within(await body.findByRole("dialog", { name: /^Publish / }));
    await expect(await dialog.findByText(/Pictures copied: site-plan.png/)).toBeInTheDocument();
    await expect(dialog.getByText(/Everyone in the organisation who can open Workflow Capture/)).toBeInTheDocument();
    const publish = dialog.getByRole("button", { name: "Publish" });
    await expect(publish).toBeDisabled();
    const choice = dialog.getByRole("combobox", { name: /^Call from / });
    await expect(requiredCaptions(choice.closest("[role=dialog]")!)).toEqual([expect.stringContaining("Call from")]);
    await userEvent.selectOptions(choice, "organization");
    await userEvent.click(publish);
    await waitFor(() => expect(args.client?.publish).toHaveBeenCalledWith(PROJECT_ID, WORKFLOW_ID, {
      source: "draft", mode: "new", row_version: 1, target_row_version: null, calls: { "step-2": "organization" },
      removed_steps: null,
    }));
  },
};

/** Publishing again names what the organisation changed and asks what to do with linked steps that would go. */
export const PublishesAgain: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: {
    client: fakeWorkflowApi({
      capabilities: async () => ({
        manage_workflows: true, manage_steps: true, approve_workflows: false,
        publish_workflows: true,
      }),
      publishPreview: fn(async (_project, _workflow, source) => buildPublishPreview({
        source: source ?? "approved", sources: ["approved", "draft"], calls: [], pictures: [],
        target: {
          id: "org-workflow-1", organization_id: ORG_ID, unique_code: "WFL-100", title: "Inspect a turbine", status: "approved", row_version: 7,
          changed_since_publish: true, versions_since_publish: 2, removed_linked_steps: ["STP-040"],
        },
      })),
    }),
  },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.click(await canvas.findByRole("button", { name: "Workflow actions" }));
    await userEvent.click(body.getByRole("menuitem", { name: "Publish to organisation" }));
    const dialog = within(await body.findByRole("dialog", { name: /^Publish / }));
    await expect(await dialog.findByText(/has been changed since it was last published \(2 versions kept since\)/)).toBeInTheDocument();
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Content" }), "draft");
    await waitFor(() => expect(args.client?.publishPreview).toHaveBeenLastCalledWith(PROJECT_ID, WORKFLOW_ID, "draft"));
    const publish = dialog.getByRole("button", { name: "Publish" });
    await expect(publish).toBeDisabled();
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: /^These steps/ }), "keep");
    await waitFor(() => expect(publish).toBeEnabled());
    await userEvent.click(publish);
    await waitFor(() => expect(args.client?.publish).toHaveBeenCalledWith(PROJECT_ID, WORKFLOW_ID, {
      source: "draft", mode: "update", row_version: 1, target_row_version: 7, calls: {}, removed_steps: "keep",
    }));
  },
};

const AUTHOR = {
  manage_workflows: true, manage_steps: true, approve_workflows: false, publish_workflows: false,
};

/** A workflow of the project offers a proposal to be derived from it, and the page opens the proposal. */
export const DerivesAProposal: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: { client: fakeWorkflowApi({ capabilities: async () => AUTHOR }) },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.click(await canvas.findByRole("button", { name: "Workflow actions" }));
    await userEvent.click(body.getByRole("menuitem", { name: "Derive proposal" }));
    const dialog = within(await body.findByRole("dialog", { name: /^Derive a proposal from WFL-001/ }));
    await userEvent.click(dialog.getByRole("button", { name: "Derive" }));
    await waitFor(() => expect(args.client?.derive).toHaveBeenCalledWith(
      { kind: "project", projectId: PROJECT_ID }, { source_workflow_id: WORKFLOW_ID },
    ));
    await expect(await body.findByText("Proposal WFL-009 created as a draft.")).toBeInTheDocument();
  },
};

/** Someone who cannot author is offered no way to derive. */
export const ReadersAreOfferedNoProposal: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: { client: fakeWorkflowApi({ capabilities: async () => ({ ...AUTHOR, manage_workflows: false, manage_steps: false }) }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("heading", { level: 1, name: /Inspect a wind turbine/ });
    await userEvent.click(canvas.getByRole("button", { name: "Workflow actions" }));
    await expect(within(document.body).getAllByRole("menuitem").length).toBeGreaterThan(0);
    await expect(within(document.body).queryByRole("menuitem", { name: "Derive proposal" })).not.toBeInTheDocument();
  },
};

const DRONE_PROPOSAL = {
  id: "workflow-9", locked: false, unique_code: "WFL-009", title: "Inspect by drone", project_id: PROJECT_ID,
  organization_id: null, status: "approved" as const, perspective: "proposed" as const, adopted_at: null,
};

/** The proposals of a workflow are a tab beside Links, with the comparison offered from its menu. */
export const ListsItsProposals: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: { client: fakeWorkflowApi({ get: async () => buildDetail({ proposals: [DRONE_PROPOSAL] }) }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("heading", { level: 1, name: /Inspect a wind turbine/ });
    await expect(canvas.queryByRole("heading", { name: "Proposals" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("tab", { name: "Proposals (1)" }));
    const list = canvas.getByRole("list", { name: "Proposals" });
    await expect(list).toHaveTextContent("WFL-009 Inspect by drone");
    await userEvent.click(canvas.getByRole("button", { name: "Proposal actions" }));
    await userEvent.click(within(document.body).getByRole("menuitem", { name: "Compare with proposals" }));
  },
};

/** A workflow with no proposals has no Proposals tab. */
export const NoProposalsHasNoTab: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: { client: fakeWorkflowApi({}) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("heading", { level: 1, name: /Inspect a wind turbine/ });
    await expect(canvas.queryByRole("tab", { name: /^Proposals/ })).not.toBeInTheDocument();
  },
};

/** Derive proposal is reachable from the Proposals tab as well as from the page's actions menu. */
export const DerivesAProposalFromTheTab: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: { client: fakeWorkflowApi({ capabilities: async () => AUTHOR, get: async () => buildDetail({ proposals: [DRONE_PROPOSAL] }) }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("tab", { name: "Proposals (1)" }));
    await userEvent.click(canvas.getByRole("button", { name: "Proposal actions" }));
    await userEvent.click(within(document.body).getByRole("menuitem", { name: "Derive proposal" }));
    await expect(await within(document.body).findByRole("dialog", { name: /^Derive a proposal from WFL-001/ })).toBeInTheDocument();
  },
};

/** An organisation's workflow has an aside too: Links says they are managed in a project, and its proposals are a tab. */
export const OrganisationWorkflowListsItsProposals: Story = {
  decorators: [ORG_ROUTE],
  args: {
    client: fakeWorkflowApi({
      get: async () => buildDetail({ project_id: null, organization_id: ORG_ID, proposals: [{ ...DRONE_PROPOSAL, project_id: null, organization_id: ORG_ID }] }),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("tab", { name: "Proposals (1)" }));
    await expect(canvas.getByRole("list", { name: "Proposals" })).toHaveTextContent("WFL-009 Inspect by drone");
    await userEvent.click(canvas.getByRole("tab", { name: "Links" }));
    await expect(canvas.getByText(/Links are managed from within a/)).toBeVisible();
  },
};

/** An approved proposal can be adopted by someone allowed to; adopting reloads the page and confirms it. */
export const AdoptsAProposal: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: {
    client: fakeWorkflowApi({
      capabilities: async () => AUTHOR,
      get: async () => buildDetail({
        perspective: "proposed", status: "approved", can_adopt: true,
        derived_from: { id: "workflow-0", locked: false, unique_code: "WFL-000", title: "Inspect by hand", project_id: PROJECT_ID, organization_id: null },
      }),
    }),
  },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.click(await canvas.findByRole("button", { name: "Workflow actions" }));
    await userEvent.click(body.getByRole("menuitem", { name: "Adopt as current" }));
    const dialog = within(await body.findByRole("dialog", { name: /^Adopt WFL-001/ }));
    await userEvent.click(await dialog.findByRole("button", { name: "Adopt" }));
    await waitFor(() => expect(args.client?.adopt).toHaveBeenCalledWith(
      { kind: "project", projectId: PROJECT_ID }, WORKFLOW_ID, { row_version: 3, archive_previous: false, comment: "" },
    ));
    await expect(await body.findByText("Adopted as the current workflow.")).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: "WFL-000 Inspect by hand" })).toBeInTheDocument();
  },
};

/** An adopted workflow says when, and a draft that cannot be adopted offers no way to. */
export const ShowsWhenItWasAdopted: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: { client: fakeWorkflowApi({ get: async () => buildDetail({ adopted_at: "2026-12-01T09:00:00Z" }) }) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Adopted")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Workflow actions" }));
    await expect(within(document.body).queryByRole("menuitem", { name: "Adopt as current" })).not.toBeInTheDocument();
  },
};

/** A proposal opens the records linked to its source, and offers the comparison with the source. */
export const OpensTheRelatedRecordsOfAProposal: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: {
    client: fakeWorkflowApi({
      capabilities: async () => AUTHOR,
      get: async () => buildDetail({
        perspective: "proposed",
        derived_from: { id: "workflow-0", locked: false, unique_code: "WFL-000", title: "Inspect by hand", project_id: PROJECT_ID, organization_id: null },
      }),
    }),
  },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.click(await canvas.findByRole("button", { name: "Workflow actions" }));
    await expect(body.getByRole("menuitem", { name: "Compare with current" })).toBeInTheDocument();
    await userEvent.click(body.getByRole("menuitem", { name: "Related records" }));
    const panel = within(await body.findByRole("dialog", { name: /^Related records of WFL-001/ }));
    await expect(await panel.findByRole("list", { name: "Related records" })).toBeInTheDocument();
    await expect(args.client?.relatedRecords).toHaveBeenCalledWith(PROJECT_ID, WORKFLOW_ID);
    await expect(args.client?.addresses).not.toHaveBeenCalled();
  },
};

/** An organisation's workflow has no related-records panel, because links belong to projects. */
export const OrganisationProposalHasNoRelatedRecords: Story = {
  decorators: [ORG_ROUTE],
  args: {
    client: fakeWorkflowApi({
      capabilities: async () => AUTHOR,
      get: async () => buildDetail({ project_id: null, organization_id: ORG_ID, perspective: "proposed" }),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Workflow actions" }));
    await expect(within(document.body).getByRole("menuitem", { name: "Derive proposal" })).toBeInTheDocument();
    await expect(within(document.body).queryByRole("menuitem", { name: "Related records" })).not.toBeInTheDocument();
    await expect(within(document.body).queryByRole("menuitem", { name: /^Compare/ })).not.toBeInTheDocument();
  },
};

/** The page opens on Details; the tab last used for this workflow, by this person, is opened next time. */
export const RemembersTheLastTab: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: { client: fakeWorkflowApi() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("heading", { level: 1, name: /Inspect a wind turbine/ });
    await expect(canvas.getByRole("tab", { name: "Details", selected: true })).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("tab", { name: "Configuration" }));
    await expect(readRememberedTab("user-1", WORKFLOW_ID)).toBe("configuration");
    await expect(readRememberedTab("another-user", WORKFLOW_ID)).toBeNull();
  },
};

/** A remembered tab is used when the address names none; the address wins over it. */
export const OpensOnTheRememberedTab: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: () => {
    mockSharedReads();
    clearRememberedTabs();
    writeRememberedTab("user-1", WORKFLOW_ID, "bpmn");
  },
  args: { client: fakeWorkflowApi() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("tab", { name: "BPMN", selected: true })).toBeInTheDocument();
  },
};

/** A remembered view the workflow now hides is not offered; the page opens on Details. */
export const RememberedHiddenViewFallsBackToDetails: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: () => {
    mockSharedReads();
    clearRememberedTabs();
    writeRememberedTab("user-1", WORKFLOW_ID, "blueprint");
  },
  args: {
    client: fakeWorkflowApi({
      get: async () => buildDetail({ hidden_views: ["blueprint"], content: buildContent({ hidden_views: ["blueprint"] }) }),
    }),
  },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByRole("tab", { name: "Details", selected: true })).toBeInTheDocument();
  },
};

/** An address that names a step shows it in the outline, whatever tab was used last, and closing the step stays there. */
export const AStepAddressOpensTheOutline: Story = {
  decorators: [withRouter(
    `/projects/${PROJECT_ID}/modules/workflow_capture/${WORKFLOW_ID}?step=step-2`, "/projects/:projectId/modules/workflow_capture/:workflowId",
  )],
  beforeEach: () => {
    mockSharedReads();
    clearRememberedTabs();
    writeRememberedTab("user-1", WORKFLOW_ID, "configuration");
  },
  args: { client: fakeWorkflowApi() },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByRole("tab", { name: "Outline", selected: true })).toBeInTheDocument();
    // The open step panel repeats the page's landmarks, so it is closed before the accessibility check.
    const panel = within(await within(document.body).findByRole("dialog", { name: /^Step / }));
    await userEvent.click(panel.getByRole("button", { name: /Close/ }));
    // Closing the step leaves the page on Outline instead of falling back to the remembered tab.
    await waitFor(() => expect(within(document.body).queryByRole("dialog", { name: /^Step / })).not.toBeInTheDocument());
    await expect(within(canvasElement).getByRole("tab", { name: "Outline", selected: true })).toBeInTheDocument();
  },
};

/** The BPMN tab is the diagram alone, and its address can name a step, which opens that step's editor on the canvas. */
export const TheBpmnTabHasNoSettingsAndOpensARequestedStep: Story = {
  decorators: [withRouter(
    `/projects/${PROJECT_ID}/modules/workflow_capture/${WORKFLOW_ID}?tab=bpmn&step=step-2`, "/projects/:projectId/modules/workflow_capture/:workflowId",
  )],
  beforeEach: mockSharedReads,
  args: { client: fakeWorkflowApi() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("tab", { name: "BPMN", selected: true })).toBeInTheDocument();
    await expect(canvas.queryByRole("heading", { name: /Workflow settings/ })).not.toBeInTheDocument();
    const editor = within(await within(document.body).findByRole("dialog", { name: /^Edit step/ }));
    await expect(editor.getByRole("heading", { name: /STP-002/ })).toBeInTheDocument();
    // Closing the editor drops the step from the address and leaves the page on the BPMN tab.
    await userEvent.click(editor.getByRole("button", { name: "Close" }));
    await waitFor(() => expect(within(document.body).queryByRole("dialog", { name: /^Edit step/ })).not.toBeInTheDocument());
    await expect(canvas.getByRole("tab", { name: "BPMN", selected: true })).toBeInTheDocument();
  },
};

/** Configuration holds the workflow's settings and its pools, lanes, areas and stages, not the Outline tab. */
export const ConfigurationHoldsTheStructure: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: { client: fakeWorkflowApi() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("heading", { level: 1, name: /Inspect a wind turbine/ });
    await userEvent.click(canvas.getByRole("tab", { name: "Outline" }));
    await expect(canvas.queryByRole("heading", { name: /Pools and lanes/ })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("tab", { name: "Configuration" }));
    await expect(await canvas.findByRole("heading", { name: /Workflow settings/ })).toBeInTheDocument();
    // The card is named for the tab, not the Details of the first tab.
    await expect(canvas.getByRole("heading", { level: 2, name: "Configuration" })).toBeInTheDocument();
    await expect(canvas.queryByRole("heading", { level: 2, name: "Details" })).not.toBeInTheDocument();
    await expect(canvas.getByRole("heading", { name: /Pools and lanes/ })).toBeInTheDocument();
    await expect(canvas.getByRole("heading", { name: /Areas/ })).toBeInTheDocument();
    await expect(canvas.getByRole("heading", { name: /Stages/ })).toBeInTheDocument();
    await expect(canvas.getByText("Lane labels")).toBeInTheDocument();
  },
};

/** The versions sit beside the title: a row opens the version, and it is restored from there. */
export const VersionsBesideTheTitle: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: {
    client: fakeWorkflowApi({
      capabilities: async () => AUTHOR,
      versions: async () => [buildVersion({ id: "version-2", version_no: 2, event: "saved", is_served: false }), buildVersion({ is_served: true })],
      version: fn(async () => buildVersionDetail()),
      restoreVersion: fn(async () => undefined as never),
    }),
  },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.click(await canvas.findByRole("button", { name: /all versions$/ }));
    const popover = within(await body.findByRole("dialog", { name: "Versions" }));
    await expect(popover.getByRole("button", { name: /Version 1.*Approved/ })).toBeInTheDocument();
    await expect(popover.queryByRole("combobox", { name: "Content shown" })).not.toBeInTheDocument();
    await userEvent.click(popover.getByRole("button", { name: /Version 1/ }));
    const viewer = within(await body.findByRole("dialog", { name: "Version 1" }));
    await expect(viewer.getByRole("table", { name: "Steps" })).toBeInTheDocument();
    await userEvent.click(viewer.getByRole("button", { name: "Restore as draft" }));
    await userEvent.click(within(await body.findByRole("dialog", { name: "Restore version 1?" })).getByRole("button", { name: "Restore" }));
    await waitFor(() => expect(args.client?.restoreVersion).toHaveBeenCalledWith(expect.anything(), WORKFLOW_ID, "version-1", 1, undefined));
  },
};

/** Someone who may not change the workflow can read a version but not restore it. */
export const ReaderCannotRestoreAVersion: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: {
    client: fakeWorkflowApi({
      capabilities: async () => ({ ...AUTHOR, manage_workflows: false, manage_steps: false }),
      versions: async () => [buildVersion({ is_served: true })],
      version: async () => buildVersionDetail(),
    }),
  },
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: /all versions$/ }));
    const popover = within(await within(document.body).findByRole("dialog", { name: "Versions" }));
    await userEvent.click(popover.getByRole("button", { name: /Version 1/ }));
    const viewer = within(await within(document.body).findByRole("dialog", { name: "Version 1" }));
    await expect(viewer.queryByRole("button", { name: "Restore as draft" })).not.toBeInTheDocument();
  },
};

/** While a revision is pending the popover offers to discard it, with the same confirmation as the actions menu. */
export const DiscardingARevisionFromTheVersions: Story = {
  decorators: [PROJECT_ROUTE],
  beforeEach: mockSharedReads,
  args: {
    client: fakeWorkflowApi({
      capabilities: async () => AUTHOR,
      get: async () => buildDetail({ has_pending_revision: true, revision: { approved_version_no: 4, showing: "draft" } }),
      versions: async () => [buildVersion({ version_no: 4, is_served: true })],
      discardRevision: fn(async () => undefined as never),
    }),
  },
  play: async ({ args, canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: /all versions$/ }));
    await userEvent.click(await within(document.body).findByRole("button", { name: "Discard revision" }));
    await userEvent.click(within(await within(document.body).findByRole("dialog", { name: "Discard this revision?" })).getByRole("button", { name: "Discard revision" }));
    await waitFor(() => expect(args.client?.discardRevision).toHaveBeenCalled());
  },
};
