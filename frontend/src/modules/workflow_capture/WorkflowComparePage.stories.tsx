import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { STRESS_TEXT } from "../../testing/stressFixtures";
import { WorkflowComparePage } from "./WorkflowComparePage";
import {
  buildContent, buildDetail, buildRelatedRecord, buildRelatedRecords, buildWorkflow, fakeWorkflowApi, mockSharedReads,
  PROJECT_ID, WORKFLOW_ID,
} from "./workflowFixtures";

const ROUTE = "/projects/:projectId/modules/workflow_capture/compare";
const at = (query: string) => withRouter(`/projects/${PROJECT_ID}/modules/workflow_capture/compare${query}`, ROUTE);

const PROPOSAL = buildWorkflow({
  id: "workflow-9", unique_code: "WFL-009", title: "Inspect by drone", perspective: "proposed",
  derived_from: { id: WORKFLOW_ID, locked: false, unique_code: "WFL-001", title: "Inspect a wind turbine", project_id: PROJECT_ID, organization_id: null },
});

/** The client with a current workflow and its proposal; each has its own steps and Pain Points. */
function client(overrides = {}) {
  return fakeWorkflowApi({
    list: fn(async () => [buildWorkflow(), PROPOSAL]),
    get: fn(async (_scope, id: string) => (id === PROPOSAL.id
      ? buildDetail({ ...PROPOSAL, purpose: "Fly a drone.", content: buildContent({ steps: [], flows: [] }) })
      : buildDetail())),
    linkedRecords: fn(async (_project, id: string) => (id === PROPOSAL.id
      ? buildRelatedRecords({ records: [] })
      : buildRelatedRecords({ records: [buildRelatedRecord()] }))),
    ...overrides,
  });
}

/** A current workflow beside one or more proposals, read-only. */
const meta: Meta<typeof WorkflowComparePage> = {
  title: "Modules/WorkflowCapture/WorkflowComparePage",
  component: WorkflowComparePage,
  decorators: [withStatefulAuth(buildUser()), withToast()],
  beforeEach: mockSharedReads,
  args: { client: client() },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof WorkflowComparePage>;

/** Naming the proposal chooses the workflow it was derived from, and each side shows its own content. */
export const ComparesAProposalWithItsSource: Story = {
  decorators: [at("?proposal=workflow-9")],
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const current = await canvas.findByRole("group", { name: /^Current: WFL-001/ });
    const proposal = await canvas.findByRole("group", { name: /^Proposal: WFL-009/ });
    await expect(await within(current).findByText("Record the condition of the blades.")).toBeInTheDocument();
    await expect(within(current).getByRole("list", { name: "Linked Pain Points" })).toHaveTextContent("PNP-001");
    await expect(within(proposal).getByText("Fly a drone.")).toBeInTheDocument();
    await expect(await within(proposal).findByText("No Pain Points are linked.")).toBeInTheDocument();
    await expect(within(proposal).getByText("This workflow has no steps.")).toBeInTheDocument();
    await expect(canvas.getByRole("combobox", { name: "Current workflow" })).toHaveDisplayValue("WFL-001 Inspect a wind turbine");
  },
};

/** Several proposals are shown at once, one column each, beside the same current workflow. */
export const ComparesSeveralProposals: Story = {
  decorators: [at("?proposal=workflow-9")],
  args: {
    client: client({
      list: fn(async () => [buildWorkflow(), PROPOSAL, { ...PROPOSAL, id: "workflow-10", unique_code: "WFL-010", title: "Inspect by robot" }]),
      get: fn(async (_scope, id: string) => buildDetail(id === WORKFLOW_ID ? {} : { id, unique_code: id === "workflow-9" ? "WFL-009" : "WFL-010", perspective: "proposed", title: id === "workflow-9" ? "Inspect by drone" : "Inspect by robot" })),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("group", { name: /^Proposal: WFL-009/ });
    await userEvent.click(canvas.getByRole("checkbox", { name: "WFL-010 Inspect by robot" }));
    await expect(await canvas.findByRole("group", { name: /^Proposal: WFL-010/ })).toBeInTheDocument();
    await expect(canvas.getByRole("group", { name: /^Proposal: WFL-009/ })).toBeInTheDocument();
    await expect(canvas.getByRole("group", { name: /^Current: WFL-001/ })).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("checkbox", { name: "WFL-009 Inspect by drone" }));
    await waitFor(() => expect(canvas.queryByRole("group", { name: /^Proposal: WFL-009/ })).not.toBeInTheDocument());
    await expect(canvas.getByRole("group", { name: /^Current: WFL-001/ })).toBeInTheDocument();
  },
};

export const ChoosingAProposalLoadsIt: Story = {
  decorators: [at("")],
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Choose a current workflow and at least one proposal to compare them.")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("checkbox", { name: "WFL-009 Inspect by drone" }));
    await expect(await canvas.findByRole("group", { name: /^Proposal: WFL-009/ })).toBeInTheDocument();
    await expect(await canvas.findByRole("group", { name: /^Current: WFL-001/ })).toBeInTheDocument();
  },
};

/** The BPMN view is shown as the server's picture and can be downloaded; a hidden view is not shown. */
export const ShowsTheViewsAsPictures: Story = {
  decorators: [at(`?current=${WORKFLOW_ID}`)],
  args: {
    client: client({
      get: fn(async () => buildDetail({ hidden_views: ["blueprint"], content: buildContent({ hidden_views: ["blueprint"] }) })),
    }),
  },
  beforeEach: () => {
    mockSharedReads();
    URL.createObjectURL = () => "blob:picture";
    URL.revokeObjectURL = () => undefined;
  },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("img", { name: "BPMN view" })).toBeInTheDocument();
    await waitFor(() => expect(args.client?.viewFile).toHaveBeenCalledWith(expect.anything(), WORKFLOW_ID, "bpmn", "svg"));
    await expect(canvas.queryByRole("img", { name: "Service blueprint view" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: /^View actions for .* BPMN$/ }));
    await expect(within(document.body).getByRole("menuitem", { name: "Export SVG picture" })).toBeInTheDocument();
    await expect(within(document.body).queryByRole("menuitem", { name: "Export BPMN file" })).not.toBeInTheDocument();
  },
};

/** A side the viewer cannot read says so; the other side is still shown. */
export const OneSideNotAvailable: Story = {
  decorators: [at(`?current=${WORKFLOW_ID}&proposal=workflow-9`)],
  args: {
    client: client({
      get: fn(async (_scope, id: string) => {
        if (id === PROPOSAL.id) throw new Error("denied");
        return buildDetail();
      }),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("group", { name: /^Current: WFL-001/ })).toBeInTheDocument();
    await expect(await canvas.findByText("denied")).toBeInTheDocument();
  },
};

export const LongText: Story = {
  decorators: [at(`?current=${WORKFLOW_ID}`)],
  args: {
    client: client({
      get: fn(async () => buildDetail({ title: STRESS_TEXT.word, purpose: STRESS_TEXT.name })),
      linkedRecords: fn(async () => buildRelatedRecords({ records: [buildRelatedRecord({ title: STRESS_TEXT.word })] })),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const side = await canvas.findByRole("group", { name: /^Current: / });
    await waitFor(() => expect(within(side).getByRole("list", { name: "Linked Pain Points" })).toBeInTheDocument());
    await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(document.documentElement.clientWidth + 1);
  },
};
