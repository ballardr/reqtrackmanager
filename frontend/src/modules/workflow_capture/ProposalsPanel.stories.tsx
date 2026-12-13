import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { DetailLayout } from "../../components/DetailLayout";
import { buildUser, withRouter, withStatefulAuth } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { ProposalList, ProposalsPanel } from "./ProposalsPanel";
import { proposalsTab } from "./proposalsTab";
import { PROJECT_ID } from "./workflowFixtures";

const SCOPE = { kind: "project" as const, projectId: PROJECT_ID };
const PROPOSAL = {
  id: "workflow-9", locked: false, unique_code: "WFL-009", title: "Inspect by drone", project_id: PROJECT_ID, organization_id: null,
  status: "draft" as const, perspective: "proposed" as const, adopted_at: null,
};

/** The proposals drawn up from a workflow, as a tab beside Links. */
const meta: Meta<typeof ProposalsPanel> = {
  title: "Modules/WorkflowCapture/ProposalsPanel",
  component: ProposalsPanel,
  decorators: [withStatefulAuth(buildUser()), withRouter("/")],
  args: {
    proposals: [PROPOSAL], scope: SCOPE,
    actions: [{ label: "Compare with proposals", onSelect: fn() }, { label: "Derive proposal", onSelect: fn() }],
  },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof ProposalsPanel>;

export const ListsProposalsWithTheirState: Story = {
  args: {
    proposals: [
      PROPOSAL,
      { ...PROPOSAL, id: "workflow-10", unique_code: "WFL-010", title: "Inspect with a robot", status: "approved", perspective: "current", adopted_at: "2026-12-01T09:00:00Z" },
    ],
  },
  play: async ({ canvasElement }) => {
    const list = within(canvasElement).getByRole("list", { name: "Proposals" });
    const rows = within(list).getAllByRole("listitem");
    await expect(rows[0]).toHaveTextContent("WFL-009 Inspect by drone");
    await expect(rows[0]).toHaveTextContent("DraftProposed");
    await expect(rows[1]).toHaveTextContent("ApprovedCurrentAdopted");
  },
};

/** Compare and Derive proposal are rows of one actions menu. */
export const OffersCompareAndDeriveInOneMenu: Story = {
  play: async ({ args, canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Proposal actions" }));
    const body = within(document.body);
    await userEvent.click(body.getByRole("menuitem", { name: "Derive proposal" }));
    await expect(args.actions[1].onSelect).toHaveBeenCalledTimes(1);
  },
};

/** A reader who may neither compare nor derive sees the list with no menu. */
export const NoActionsDrawsNoMenu: Story = {
  args: { actions: [] },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByRole("button", { name: "Proposal actions" })).not.toBeInTheDocument();
  },
};

/** A proposal the viewer cannot open is unavailable and shows no state. */
export const ALockedProposalIsUnavailable: Story = {
  args: { proposals: [{ id: "w", locked: true, unique_code: null, title: null, project_id: null, organization_id: null, status: null, perspective: null, adopted_at: null }] },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("A workflow that is not available to you")).toBeInTheDocument();
  },
};

/** Beside Links the tab's label carries the count, and the tab is not selected until it is chosen. */
export const IsATabBesideLinks: Story = {
  render: (args) => {
    const tab = proposalsTab({ proposals: args.proposals, scope: args.scope, onDerive: fn() });
    return <DetailLayout aside={<div>Links content</div>} extraTabs={tab ? [tab] : []}><h1>Page</h1></DetailLayout>;
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getAllByRole("tab").map((tab) => tab.textContent)).toEqual(["Links", "Proposals (1)"]);
    await expect(canvas.getByRole("tab", { name: "Links" })).toHaveAttribute("aria-selected", "true");
    await userEvent.click(canvas.getByRole("tab", { name: "Proposals (1)" }));
    await expect(canvas.getByRole("list", { name: "Proposals" })).toBeVisible();
    await expect(canvas.getByText("Links content")).not.toBeVisible();
  },
};

/** With no proposals there is no tab, so the aside stays as quiet as any other page's. */
export const NoProposalsHasNoTab: Story = {
  render: () => {
    const tab = proposalsTab({ proposals: [], scope: SCOPE, onDerive: fn() });
    return <DetailLayout aside={<div>Links content</div>} extraTabs={tab ? [tab] : []}><h1>Page</h1></DetailLayout>;
  },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByRole("tab")).not.toBeInTheDocument();
  },
};

export const LongText: Story = {
  render: (args) => (
    <TextStress width={420} render={(long) => (
      <ProposalList
        scope={args.scope}
        proposals={[
          { ...PROPOSAL, title: long ? STRESS_TEXT.word : "Short" },
          { ...PROPOSAL, id: "workflow-10", unique_code: "WFL-010", title: long ? STRESS_TEXT.name : "Other", status: "approved" },
        ]}
      />
    )} />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};
