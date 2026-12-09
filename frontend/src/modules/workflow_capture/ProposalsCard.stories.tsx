import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, within } from "storybook/test";

import { buildUser, withRouter, withStatefulAuth } from "../../testing/storybook-helpers";
import { expectStressStable, STRESS_TEXT } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { ProposalList, ProposalsCard } from "./ProposalsCard";
import { PROJECT_ID } from "./workflowFixtures";

const SCOPE = { kind: "project" as const, projectId: PROJECT_ID };
const PROPOSAL = {
  id: "workflow-9", locked: false, unique_code: "WFL-009", title: "Inspect by drone", project_id: PROJECT_ID, organization_id: null,
  status: "draft" as const, perspective: "proposed" as const, adopted_at: null,
};

/** The proposals drawn up from a workflow, on its page. */
const meta: Meta<typeof ProposalsCard> = {
  title: "Modules/WorkflowCapture/ProposalsCard",
  component: ProposalsCard,
  decorators: [withStatefulAuth(buildUser()), withRouter("/")],
  args: { proposals: [PROPOSAL], scope: SCOPE, comparePath: `/projects/${PROJECT_ID}/modules/workflow_capture/compare?current=workflow-1&proposal=workflow-9` },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<typeof ProposalsCard>;

export const ListsProposalsWithTheirState: Story = {
  args: {
    proposals: [
      PROPOSAL,
      { ...PROPOSAL, id: "workflow-10", unique_code: "WFL-010", title: "Inspect with a robot", status: "active", perspective: "current", adopted_at: "2026-12-01T09:00:00Z" },
    ],
  },
  play: async ({ canvasElement }) => {
    const list = within(canvasElement).getByRole("list", { name: "Proposals" });
    const rows = within(list).getAllByRole("listitem");
    await expect(rows[0]).toHaveTextContent("WFL-009 Inspect by drone");
    await expect(rows[0]).toHaveTextContent("DraftProposed");
    await expect(rows[1]).toHaveTextContent("ActiveCurrentAdopted");
    await expect(within(canvasElement).getByRole("link", { name: "Compare" })).toHaveAttribute("href", expect.stringContaining("/compare?"));
  },
};

/** A proposal the viewer cannot open is unavailable and shows no state. */
export const ALockedProposalIsUnavailable: Story = {
  args: { proposals: [{ id: "w", locked: true, unique_code: null, title: null, project_id: null, organization_id: null, status: null, perspective: null, adopted_at: null }] },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("A workflow that is not available to you")).toBeInTheDocument();
  },
};

export const NoProposalsDrawsNothing: Story = {
  args: { proposals: [] },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByRole("list", { name: "Proposals" })).not.toBeInTheDocument();
  },
};

export const LongText: Story = {
  render: (args) => (
    <TextStress width={420} render={(long) => (
      <ProposalList
        scope={args.scope}
        proposals={[
          { ...PROPOSAL, title: long ? STRESS_TEXT.word : "Short" },
          { ...PROPOSAL, id: "workflow-10", unique_code: "WFL-010", title: long ? STRESS_TEXT.name : "Other", status: "active" },
        ]}
      />
    )} />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};
