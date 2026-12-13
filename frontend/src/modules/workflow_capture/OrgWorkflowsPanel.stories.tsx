import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { filterFields } from "../../testing/filterFields";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { OrgWorkflowsPanel } from "./OrgWorkflowsPanel";
import { buildWorkflow, fakeWorkflowApi, ORG_ID, WORKFLOWS } from "./workflowFixtures";

const ORG_WORKFLOWS = WORKFLOWS.map((w) => ({ ...w, project_id: null, organization_id: ORG_ID }));

/** The organisation's own workflows on Org Resources. */
const meta: Meta<typeof OrgWorkflowsPanel> = {
  title: "Modules/WorkflowCapture/OrgWorkflowsPanel",
  component: OrgWorkflowsPanel,
  decorators: [withStatefulAuth(buildUser()), withRouter(`/orgs/${ORG_ID}/resources/workflows`), withToast()],
  args: { orgId: ORG_ID, client: fakeWorkflowApi({ list: async () => ORG_WORKFLOWS }) },
};
export default meta;

type Story = StoryObj<typeof OrgWorkflowsPanel>;

export const ListsTheOrganisationsWorkflows: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = await canvas.findByRole("table", { name: "Organisation workflows" });
    for (const name of ["Code", "Title", "Perspective", "Status", "Owner", "Steps"]) {
      await expect(within(table).getByRole("columnheader", { name })).toBeInTheDocument();
    }
    await expect(within(table).getByText("Inspect with automatic upload")).toBeInTheDocument();
    await expect(within(table).getByText("Proposed")).toBeInTheDocument();
    await expect(within(table).getByText("Approved")).toBeInTheDocument();
    await expect(within(table).getByText("Inspect a wind turbine").closest("tr")!.querySelector("a")).toHaveAttribute(
      "href", `/orgs/${ORG_ID}/modules/workflow_capture/workflows/workflow-1`,
    );
  },
};

export const HeaderSortOrdersByTitle: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = await canvas.findByRole("table", { name: "Organisation workflows" });
    await userEvent.click(within(table).getByRole("button", { name: "Title" }));
    await userEvent.click(within(table).getByRole("button", { name: /Title/ }));
    await waitFor(() => expect(within(table).getAllByRole("row")[1]).toHaveTextContent("Inspect with automatic upload"));
  },
};

/** The filters are reached the same way in either arrangement, and one in use asks the server for archived workflows. */
export const ShowArchivedAsksForArchivedWorkflows: Story = {
  args: { client: fakeWorkflowApi({ list: fn(async () => ORG_WORKFLOWS) }) },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Organisation workflows" });
    const fields = await filterFields(canvas);
    await userEvent.click(fields.getByRole("checkbox", { name: "Show archived" }));
    await waitFor(() => expect(args.client!.list).toHaveBeenLastCalledWith(
      { kind: "org", organizationId: ORG_ID }, { include_archived: true, search: undefined },
    ));
  },
};

export const Empty: Story = {
  args: { client: fakeWorkflowApi({ list: async () => [] }) },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("The organisation has no workflows of its own yet.")).toBeInTheDocument();
  },
};

export const LoadFailure: Story = {
  args: { client: fakeWorkflowApi({ list: async () => { throw new Error("offline"); } }) },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByRole("alert")).toBeInTheDocument();
  },
};

export const LongText: Story = {
  render: (args) => (
    <TextStress
      width={1000}
      render={(long) => (
        <OrgWorkflowsPanel
          {...args}
          client={fakeWorkflowApi({
            list: async () => [1, 2].map((n) => buildWorkflow({
              id: `w-${n}`, unique_code: `WFL-00${n}`, title: long ? STRESS_TEXT.name : "Inspect",
              owner: { type: "org_group", id: "g", label: long ? STRESS_TEXT.word : "Team", member_count: 2, exists: true },
              organization_id: ORG_ID, project_id: null, has_pending_revision: true,
            })),
          })}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("table")).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};

/** An organisation author imports a BPMN file from the list's actions menu. */
export const AnAuthorImportsABpmnFile: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Organisation workflows" });
    await userEvent.click(await canvas.findByRole("button", { name: "List actions" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Import BPMN file" }));
    await expect(await within(document.body).findByRole("dialog", { name: "Import BPMN file" })).toBeInTheDocument();
  },
};
