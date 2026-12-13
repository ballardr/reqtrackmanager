import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { ApiError } from "../../api/client";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { STRESS_TEXT } from "../../testing/stressFixtures";
import { RelatedRecordsPanel } from "./RelatedRecordsPanel";
import { buildRelatedRecord, buildRelatedRecords, buildWorkflow, fakeWorkflowApi, PROJECT_ID } from "./workflowFixtures";

const WORKFLOW = { id: "workflow-9", unique_code: "WFL-009", organization_id: null };
const STEPS = [
  { id: "step-a", unique_code: "STP-010", name: "Fly by drone" },
  { id: "step-b", unique_code: "STP-011", name: "Upload the report" },
];

/** The records linked to a source workflow, with Addresses links made only on request. */
const meta: Meta<typeof RelatedRecordsPanel> = {
  title: "Modules/WorkflowCapture/RelatedRecordsPanel",
  component: RelatedRecordsPanel,
  decorators: [withStatefulAuth(buildUser()), withRouter("/"), withToast()],
  args: {
    client: fakeWorkflowApi(), projectId: PROJECT_ID, workflow: WORKFLOW, steps: STEPS, canLink: true, onClose: fn(), onLinked: fn(),
  },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof RelatedRecordsPanel>;

const panelOf = async () => within(await within(document.body).findByRole("dialog", { name: /^Related records of / }));

/** Opening the panel lists Pain Points and writes nothing. */
export const ListsPainPointsAndWritesNothing: Story = {
  play: async ({ args }) => {
    const panel = await panelOf();
    const list = await panel.findByRole("list", { name: "Related records" });
    await expect(within(list).getAllByRole("listitem")).toHaveLength(2);
    await expect(within(list).getByText(/Pain Point · Occurs at STP-001 Fly the pattern/)).toBeInTheDocument();
    await expect(within(list).getByText("Addressed by this workflow")).toBeInTheDocument();
    await expect(panel.getByRole("combobox", { name: "Record type" })).toHaveDisplayValue("Pain Points (2)");
    await expect(args.client.addresses).not.toHaveBeenCalled();
  },
};

/** A link is made only from a row's action, to the whole workflow or to the step chosen. */
export const LinksToTheWorkflowOnRequest: Story = {
  play: async ({ args }) => {
    const panel = await panelOf();
    const row = (await panel.findAllByRole("listitem"))[0];
    await userEvent.click(within(row).getByRole("button", { name: "Actions for PNP-001" }));
    await userEvent.click(within(document.body).getByRole("menuitem", { name: "Link to workflow" }));
    await waitFor(() => expect(args.client.addresses).toHaveBeenCalledWith(PROJECT_ID, "workflow-9", {
      record_type: "pain_point", record_id: "pain-1",
    }));
    await expect(args.onLinked).toHaveBeenCalled();
    await waitFor(() => expect(args.client.relatedRecords).toHaveBeenCalledTimes(2));
  },
};

export const LinksToAChosenStep: Story = {
  args: { initialStepId: "step-b" },
  play: async ({ args }) => {
    const panel = await panelOf();
    await expect(await panel.findByRole("combobox", { name: "Link to step" })).toHaveDisplayValue("STP-011 Upload the report");
    const row = (await panel.findAllByRole("listitem"))[0];
    await userEvent.click(within(row).getByRole("button", { name: "Actions for PNP-001" }));
    await userEvent.click(within(document.body).getByRole("menuitem", { name: "Link to STP-011" }));
    await waitFor(() => expect(args.client.addresses).toHaveBeenCalledWith(PROJECT_ID, "workflow-9", {
      record_type: "pain_point", record_id: "pain-1", step_id: "step-b",
    }));
  },
};

/** A record already addressed by the workflow offers no second link to it. */
export const AnAddressedRecordOffersNoSecondLink: Story = {
  play: async () => {
    const panel = await panelOf();
    const row = (await panel.findAllByRole("listitem"))[1];
    await expect(within(row).queryByRole("button", { name: /Actions for/ })).not.toBeInTheDocument();
  },
};

/** Risks are listed under All types, with their own counts. */
export const FiltersByType: Story = {
  play: async () => {
    const panel = await panelOf();
    await userEvent.selectOptions(await panel.findByRole("combobox", { name: "Record type" }), "");
    await expect(within(await panel.findByRole("list", { name: "Related records" })).getAllByRole("listitem")).toHaveLength(3);
    await userEvent.selectOptions(panel.getByRole("combobox", { name: "Record type" }), "risk");
    await expect(within(panel.getByRole("list", { name: "Related records" })).getAllByRole("listitem")).toHaveLength(1);
  },
};

/** Without the right to link, nothing offers a link. */
export const ReadOnlyOffersNoLinks: Story = {
  args: { canLink: false },
  play: async () => {
    const panel = await panelOf();
    await panel.findByRole("list", { name: "Related records" });
    await expect(panel.queryByRole("button", { name: /Actions for/ })).not.toBeInTheDocument();
    await expect(panel.queryByRole("combobox", { name: "Link to step" })).not.toBeInTheDocument();
  },
};

/** A source the viewer cannot open lists nothing and says why. */
export const SourceNotAvailable: Story = {
  args: {
    client: fakeWorkflowApi({
      relatedRecords: fn(async () => ({ source: { id: "workflow-2", locked: true, unique_code: null, title: null, project_id: null, organization_id: null }, types: [], records: [] })),
    }),
  },
  play: async () => {
    const panel = await panelOf();
    await expect(await panel.findByText(/is not available to you, so its linked records are not shown/)).toBeInTheDocument();
  },
};

/** A workflow that replaces none has no default source; choosing one reads that workflow's links. */
export const NoDefaultSourceUntilOneIsChosen: Story = {
  args: {
    client: fakeWorkflowApi({
      list: fn(async () => [buildWorkflow(), buildWorkflow({ id: "workflow-2", unique_code: "WFL-002", title: "Inspect with automatic upload" })]),
      relatedRecords: fn(async (_project: string, _id: string, source?: string) => (
        source ? buildRelatedRecords() : { source: null, types: [], records: [] }
      )),
    }),
  },
  play: async ({ args }) => {
    const panel = await panelOf();
    await expect(await panel.findByText(/replaces no other/)).toBeInTheDocument();
    await userEvent.selectOptions(await panel.findByRole("combobox", { name: "Records linked to" }), "workflow-2");
    await expect(await panel.findByRole("list", { name: "Related records" })).toBeInTheDocument();
    await waitFor(() => expect(args.client.relatedRecords).toHaveBeenLastCalledWith(PROJECT_ID, "workflow-9", "workflow-2"));
  },
};

export const ALinkRefusalIsShown: Story = {
  args: { client: fakeWorkflowApi({ addresses: fn(async () => { throw new ApiError(403, "You may not add links here."); }) }) },
  play: async ({ args }) => {
    const panel = await panelOf();
    const row = (await panel.findAllByRole("listitem"))[0];
    await userEvent.click(within(row).getByRole("button", { name: "Actions for PNP-001" }));
    await userEvent.click(within(document.body).getByRole("menuitem", { name: "Link to workflow" }));
    await expect(await within(document.body).findByText("You may not add links here.")).toBeInTheDocument();
    await expect(args.onLinked).not.toHaveBeenCalled();
  },
};

export const LongText: Story = {
  args: {
    client: fakeWorkflowApi({
      relatedRecords: fn(async () => buildRelatedRecords({
        records: [
          buildRelatedRecord({ title: STRESS_TEXT.word, on_step: { id: "s", unique_code: "STP-001", name: STRESS_TEXT.word } }),
          buildRelatedRecord({ id: "pain-2", code: "PNP-002", title: STRESS_TEXT.name }),
        ],
      })),
    }),
  },
  play: async () => {
    const panel = await panelOf();
    await expect(await panel.findByRole("list", { name: "Related records" })).toBeInTheDocument();
    const dialog = await within(document.body).findByRole("dialog", { name: /^Related records of / });
    await expect(dialog.scrollWidth).toBeLessThanOrEqual(dialog.clientWidth + 1);
    for (const row of panel.getAllByRole("listitem")) await expect(row.scrollWidth).toBeLessThanOrEqual(row.clientWidth + 1);
  },
};
