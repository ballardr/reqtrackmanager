import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { STRESS_TEXT } from "../../testing/stressFixtures";
import { parseReading } from "./readings";
import { WorkflowComparePage } from "./WorkflowComparePage";
import {
  buildContent, buildDetail, buildRelatedRecord, buildRelatedRecords, buildVersion, buildVersionDetail, buildWorkflow,
  fakeWorkflowApi, mockSharedReads, PROJECT_ID, WORKFLOW_ID,
} from "./workflowFixtures";

const ROUTE = "/projects/:projectId/modules/workflow_capture/compare";
const at = (query: string) => withRouter(`/projects/${PROJECT_ID}/modules/workflow_capture/compare${query}`, ROUTE);

const SECOND = buildWorkflow({ id: "workflow-9", unique_code: "WFL-009", title: "Inspect by drone" });

const CODES: Record<string, string> = { a: "WFL-001", b: "WFL-002", c: "WFL-003", d: "WFL-004", e: "WFL-005" };
/** A workflow's detail by its id, with the code the list gives it so no two readings share one. */
const detailOf = (id: string, overrides = {}) => buildDetail({ id, unique_code: CODES[id] ?? (id === WORKFLOW_ID ? "WFL-001" : "WFL-009"), ...overrides });

/** The client with two workflows; each has its own steps and Pain Points. */
function client(overrides = {}) {
  return fakeWorkflowApi({
    list: fn(async () => [buildWorkflow(), SECOND]),
    get: fn(async (_scope, id: string) => (id === SECOND.id
      ? buildDetail({ ...SECOND, purpose: "Fly a drone.", content: buildContent({ steps: [], flows: [] }) })
      : buildDetail())),
    linkedRecords: fn(async (_project, id: string) => (id === SECOND.id
      ? buildRelatedRecords({ records: [] })
      : buildRelatedRecords({ records: [buildRelatedRecord()] }))),
    ...overrides,
  });
}

/** Two to four workflows, or versions of them, side by side and read-only. */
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

/** A reading is a workflow, or a workflow and one of its versions. */
export const ReadsAnAddressedReading: Story = {
  decorators: [at("")],
  play: async () => {
    await expect(parseReading("workflow-1")).toEqual({ workflowId: "workflow-1", versionId: null });
    await expect(parseReading("workflow-1:version-2")).toEqual({ workflowId: "workflow-1", versionId: "version-2" });
  },
};

export const ComparesTwoWorkflows: Story = {
  decorators: [at(`?reading=${WORKFLOW_ID}&reading=workflow-9`)],
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const first = await canvas.findByRole("group", { name: /^Reading 1: WFL-001/ });
    const second = await canvas.findByRole("group", { name: /^Reading 2: WFL-009/ });
    await expect(await within(first).findByText("Record the condition of the blades.")).toBeInTheDocument();
    await expect(await within(first).findByRole("list", { name: "Linked Pain Points" })).toHaveTextContent("PNP-001");
    await expect(within(second).getByText("Fly a drone.")).toBeInTheDocument();
    await expect(await within(second).findByText("No Pain Points are linked.")).toBeInTheDocument();
    await expect(within(second).getByText("This workflow has no steps.")).toBeInTheDocument();
  },
};

/** One workflow is not a comparison; a second is chosen from the list, and a fifth is not offered. */
export const NeedsTwoReadings: Story = {
  decorators: [at(`?reading=${WORKFLOW_ID}`)],
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Choose two to four workflows to compare them.")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("checkbox", { name: "WFL-009 Inspect by drone" }));
    await expect(await canvas.findByRole("group", { name: /^Reading 2: WFL-009/ })).toBeInTheDocument();
  },
};

export const OffersAtMostFourReadings: Story = {
  decorators: [at("?reading=a&reading=b&reading=c&reading=d")],
  args: {
    client: client({
      list: fn(async () => ["a", "b", "c", "d", "e"].map((id, n) => buildWorkflow({ id, unique_code: `WFL-00${n + 1}`, title: `Workflow ${id}` }))),
      get: fn(async (_scope, id: string) => detailOf(id, { title: `Workflow ${id}` })),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("group", { name: /^Reading 4:/ });
    await expect(canvas.getByRole("checkbox", { name: "WFL-005 Workflow e" })).toBeDisabled();
    await userEvent.click(canvas.getByRole("checkbox", { name: "WFL-001 Workflow a" }));
    await waitFor(() => expect(canvas.getByRole("checkbox", { name: "WFL-005 Workflow e" })).toBeEnabled());
  },
};

/** A kept version is read in place of the one in use; its content is the version's. */
export const ReadsAKeptVersion: Story = {
  decorators: [at(`?reading=${WORKFLOW_ID}&reading=workflow-9`)],
  args: {
    client: client({
      versions: fn(async (_scope, id: string) => (id === WORKFLOW_ID ? [buildVersion({ id: "version-1", version_no: 1, is_served: true })] : [])),
      version: fn(async () => buildVersionDetail({ id: "version-1", title: "Inspect (version 1)", purpose: "The first agreed purpose." })),
    }),
  },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    const first = await canvas.findByRole("group", { name: /^Reading 1:/ });
    await userEvent.selectOptions(await within(first).findByRole("combobox", { name: "Version" }), "version-1");
    await expect(await canvas.findByText("The first agreed purpose.")).toBeInTheDocument();
    await waitFor(() => expect(args.client?.version).toHaveBeenCalledWith(expect.anything(), WORKFLOW_ID, "version-1"));
    await waitFor(() => expect(args.client?.viewFile).toHaveBeenCalledWith(expect.anything(), WORKFLOW_ID, "bpmn", "svg", undefined, "version-1"));
  },
};

/** The BPMN view is shown as the server's picture and can be downloaded; a hidden view is not shown. */
export const ShowsTheViewsAsPictures: Story = {
  decorators: [at(`?reading=${WORKFLOW_ID}&reading=workflow-9`)],
  args: {
    client: client({
      get: fn(async (_scope, id: string) => detailOf(id, { hidden_views: ["blueprint"], content: buildContent({ hidden_views: ["blueprint"] }) })),
    }),
  },
  beforeEach: () => {
    mockSharedReads();
    URL.createObjectURL = () => "blob:picture";
    URL.revokeObjectURL = () => undefined;
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect((await canvas.findAllByRole("img", { name: "BPMN view" })).length).toBeGreaterThan(0);
    await expect(canvas.queryByRole("img", { name: "Service blueprint view" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getAllByRole("button", { name: /^View actions for .* BPMN$/ })[0]);
    await expect(within(document.body).getByRole("menuitem", { name: "Export SVG picture" })).toBeInTheDocument();
    await expect(within(document.body).queryByRole("menuitem", { name: "Export BPMN file" })).not.toBeInTheDocument();
  },
};

/** A reading the viewer cannot read says so; the other is still shown. */
export const OneReadingNotAvailable: Story = {
  decorators: [at(`?reading=${WORKFLOW_ID}&reading=workflow-9`)],
  args: {
    client: client({
      get: fn(async (_scope, id: string) => {
        if (id === SECOND.id) throw new Error("denied");
        return buildDetail();
      }),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("group", { name: /^Reading 1: WFL-001/ })).toBeInTheDocument();
    await expect(await canvas.findByText("denied")).toBeInTheDocument();
  },
};

export const LongText: Story = {
  decorators: [at(`?reading=${WORKFLOW_ID}&reading=workflow-9`)],
  args: {
    client: client({
      get: fn(async (_scope, id: string) => detailOf(id, { title: STRESS_TEXT.word, purpose: STRESS_TEXT.name })),
      linkedRecords: fn(async () => buildRelatedRecords({ records: [buildRelatedRecord({ title: STRESS_TEXT.word })] })),
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const side = await canvas.findByRole("group", { name: /^Reading 1: / });
    await waitFor(() => expect(within(side).getByRole("list", { name: "Linked Pain Points" })).toBeInTheDocument());
    await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(document.documentElement.clientWidth + 1);
  },
};
