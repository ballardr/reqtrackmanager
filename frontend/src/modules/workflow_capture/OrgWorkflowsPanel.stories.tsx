import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { filterFields } from "../../testing/filterFields";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { OrgWorkflowsPanel } from "./OrgWorkflowsPanel";
import { buildVersion, buildWorkflow, fakeWorkflowApi, ORG_ID, WORKFLOWS } from "./workflowFixtures";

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
    for (const name of ["Code", "Title", "Status", "Owner"]) {
      await expect(within(table).getByRole("columnheader", { name })).toBeInTheDocument();
    }
    // Steps is offered in the column chooser and off until chosen.
    await expect(within(table).queryByRole("columnheader", { name: "Steps" })).not.toBeInTheDocument();
    await expect(within(table).getByText("Inspect with automatic upload")).toBeInTheDocument();
    await expect(within(table).getByText("Approved")).toBeInTheDocument();
    await expect(within(table).getByText("Inspect a wind turbine").closest("tr")!.querySelector("a")).toHaveAttribute(
      "href", `/orgs/${ORG_ID}/modules/workflow_capture/workflows/workflow-1`,
    );
  },
};

/** A workflow with kept versions has a chevron; opening it lists the versions, each a link that opens the workflow at it. */
export const AWorkflowOpensItsVersionsInPlace: Story = {
  args: {
    client: fakeWorkflowApi({
      list: async () => ORG_WORKFLOWS,
      versions: fn(async () => [
        buildVersion({ id: "v-2", version_no: 2, event: "approved", is_served: true }),
        buildVersion({ id: "v-1", version_no: 1, event: "submitted" }),
      ]),
    }),
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    const table = await canvas.findByRole("table", { name: "Organisation workflows" });
    // Only the workflow that has versions has a chevron.
    await expect(within(table).getAllByRole("button", { name: /kept versions? of/ })).toHaveLength(1);
    const toggle = within(table).getByRole("button", { name: "Show the 2 kept versions of WFL-002" });
    await expect(toggle).toHaveAttribute("aria-expanded", "false");
    await expect(args.client!.versions).not.toHaveBeenCalled();
    await userEvent.click(toggle);
    await expect(toggle).toHaveAttribute("aria-expanded", "true");
    const list = await within(table).findByRole("list", { name: "Versions of WFL-002" });
    await expect(args.client!.versions).toHaveBeenCalledWith({ kind: "org", organizationId: ORG_ID }, "workflow-2");
    const links = within(list).getAllByRole("link");
    await expect(links[0]).toHaveAttribute("href", `/orgs/${ORG_ID}/modules/workflow_capture/workflows/workflow-2?version=v-2`);
    await expect(links[1]).toHaveAttribute("href", `/orgs/${ORG_ID}/modules/workflow_capture/workflows/workflow-2?version=v-1`);
    await expect(links[1]).toHaveTextContent("Version 1");
    // The workflow's own link still opens the workflow.
    await expect(within(table).getByRole("link", { name: "WFL-002" })).toHaveAttribute(
      "href", `/orgs/${ORG_ID}/modules/workflow_capture/workflows/workflow-2`,
    );
    await userEvent.click(within(table).getByRole("button", { name: "Hide the 2 kept versions of WFL-002" }));
    await expect(within(table).queryByRole("list", { name: "Versions of WFL-002" })).not.toBeInTheDocument();
  },
};

/** While a revision is pending, the approved version still in use is marked, and every version opens through the page's version choice. */
export const ARevisedWorkflowLinksEveryVersionWithItsChoice: Story = {
  args: {
    client: fakeWorkflowApi({
      list: async () => [buildWorkflow({
        id: "workflow-3", unique_code: "WFL-003", status: "approved", has_pending_revision: true, version_count: 1,
        organization_id: ORG_ID, project_id: null,
      })],
      versions: async () => [buildVersion({ id: "v-1", version_no: 1, event: "approved", is_served: true })],
    }),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Show the 1 kept version of WFL-003" }));
    const link = await canvas.findByRole("link", { name: /Version 1/ });
    await expect(link).toHaveAttribute("href", `/orgs/${ORG_ID}/modules/workflow_capture/workflows/workflow-3?version=v-1`);
    await expect(within(link).getByText("In use")).toBeInTheDocument();
  },
};

/** The versions of a workflow hang from its chevron: one line runs to the last version with a branch to each, and the In use marker has its own slot. */
function treeStory(count: number, served: number): Story {
  return {
    args: {
      client: fakeWorkflowApi({
        list: async () => [buildWorkflow({
          id: "workflow-9", unique_code: "WFL-009", status: "approved", has_pending_revision: true, version_count: count,
          organization_id: ORG_ID, project_id: null,
        })],
        versions: async () => Array.from({ length: count }, (_, i) => count - i).map((n) => buildVersion({
          id: `v-${n}`, version_no: n, event: n === 1 ? "submitted" : "approved", is_served: n === served,
          created_by: { type: "user", id: "u", label: n % 2 === 0 ? "Priya Natarajan-Featherstonehaugh" : "Jo", member_count: null, exists: true },
        })),
      }),
    },
    play: async ({ canvasElement }) => {
      const canvas = within(canvasElement);
      const toggle = await canvas.findByRole("button", { name: `Show the ${count} kept versions of WFL-009` });
      await userEvent.click(toggle);
      const list = await canvas.findByRole("list", { name: "Versions of WFL-009" });
      const rows = Array.from(list.querySelectorAll("li"));
      await expect(rows).toHaveLength(count);
      const lines = rows.map((li) => li.querySelector(".tree-row__line")!.getBoundingClientRect());
      const stem = canvasElement.querySelector(".tree-row__stem")!.getBoundingClientRect();
      const glyph = toggle.getBoundingClientRect();
      // One line, centred under the chevron, with no gap between the chevron's stem and the first version.
      for (const line of lines) await expect(Math.abs(line.left - (glyph.left + glyph.width / 2))).toBeLessThan(2);
      await expect(Math.abs(lines[0].top - stem.bottom)).toBeLessThan(3);
      // It runs through every version but the last and stops at the last version's branch, level with its text.
      rows.slice(0, -1).forEach((li, i) => { expect(Math.abs(lines[i].bottom - li.getBoundingClientRect().bottom)).toBeLessThan(2); });
      const last = rows[rows.length - 1].querySelector("a")!.getBoundingClientRect();
      await expect(Math.abs(lines[lines.length - 1].bottom - (last.top + last.height / 2))).toBeLessThan(3);
      // The marker sits in the slot after the number, whatever the length of the summary beside it.
      const pill = within(list).getByText("In use").getBoundingClientRect();
      const link = rows[count - served].querySelector("a")!;
      const gap = parseFloat(getComputedStyle(link).columnGap);
      const slot = link.getBoundingClientRect().left + 5.5 * parseFloat(getComputedStyle(document.documentElement).fontSize) + gap;
      await expect(Math.abs(pill.left - slot)).toBeLessThan(8);
    },
  };
}

export const TwoVersionsDrawAsATree: Story = treeStory(2, 2);
export const ThreeVersionsDrawAsATree: Story = treeStory(3, 2);
export const ManyVersionsDrawAsATree: Story = treeStory(8, 5);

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
      { kind: "org", organizationId: ORG_ID }, { include_archived: true, search: undefined, types: [] },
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
              organization_id: ORG_ID, project_id: null, has_pending_revision: true, version_count: n,
            })),
            versions: async () => [
              buildVersion({
                id: "v-2", version_no: 2, event: "approved", is_served: true,
                created_by: { type: "user", id: "u", label: long ? STRESS_TEXT.word : "Avery Quinn", member_count: null, exists: true },
              }),
              buildVersion({ id: "v-1", version_no: 1, event: "submitted" }),
            ],
          })}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("table")).toHaveLength(2));
    // Both renders have their versions open, so the version rows are checked beside the cells of the list.
    for (const toggle of await within(canvasElement).findAllByRole("button", { name: /Show the 2 kept versions of WFL-002/ })) {
      await userEvent.click(toggle);
    }
    await waitFor(() => expect(within(canvasElement).getAllByRole("list", { name: "Versions of WFL-002" })).toHaveLength(2));
    await expectStressStable(canvasElement);
    // A version row keeps one line whatever its text holds (the list opts out of the grid rule for its stacked links).
    const heights = within(canvasElement).getAllByRole("list", { name: "Versions of WFL-002" })
      .map((list) => Array.from(list.querySelectorAll("li")).map((li) => Math.round(li.getBoundingClientRect().height)));
    await expect(heights[1]).toEqual(heights[0]);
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
