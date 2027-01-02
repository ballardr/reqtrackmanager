import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildGraph, buildGraphNode } from "../../testing/artefactLinksFixtures";
import { buildEndState, buildUser, withAuth, withRouter, withToast } from "../../testing/storybook-helpers";
import { StrategyDetailPage } from "./StrategyDetailPage";
import type { Strategy } from "./types";
import { buildStrategy, effectiveStrategyTypes } from "./strategyFixtures";
import { chooseRecordAction, recordActionNames } from "../../testing/recordActions";
import { currentLifecycleStep } from "../../testing/lifecycleTrack";
import { answerRecordAccess, asReader } from "../../testing/recordAccessFixtures";
import { expectReaderPage } from "../../testing/readerView";

const PROJECT_ID = "project-1";
const STRATEGY_ID = "strategy-1";

function strategy(overrides: Partial<Strategy> = {}): Strategy {
  return buildStrategy({
    id: STRATEGY_ID, current_state: "We are #3 in the region.", desired_future_state: "We are #1 in the region.",
    rationale: "Market analysis shows a clear opening.", expected_outcomes: "Revenue up 20%.", constraints: "Limited hiring budget.",
    measures_of_success: "Market share.", status: "under_review", version_number: 2, is_locked: false, ...overrides,
  });
}

const LINKED_DECISION = buildGraphNode({ type: "decision", id: "dec-1", type_label: "Decision", label: "DEC-001 Use Postgres", status: null });

function mockDetailApis(current: Strategy) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    const access = answerRecordAccess(path);
    if (access) return access;
    if (path.endsWith("/end-state")) {
      return buildEndState({
        state: current.status, kind: current.status === "withdrawn" ? "withdrawn" : "approved",
        can_withdraw: current.status === "active", can_abandon: current.status === "draft" || current.status === "under_review",
        can_reinstate: current.status === "withdrawn", can_restart: current.status === "withdrawn",
      });
    }
    if (path.endsWith("/strategy-types")) return effectiveStrategyTypes();
    if (path.endsWith(`/strategies/${STRATEGY_ID}`)) return current;
    if (path.endsWith("/versions")) return [];
    if (path.includes("/comments")) return [];
    if (path.includes("/files")) return [];
    if (path.includes("/artefacts/strategy/") && path.includes("/link-graph")) return buildGraph([[LINKED_DECISION]]);
    if (path.endsWith("/requirements")) return [];
    throw new Error(`Unmocked GET: ${path}`);
  });
}

/** A routed page: stories go through `withRouter`/`withAuth` rather than passing props, as in `modules/decisions/DecisionDetailPage.stories.tsx`. */
const meta: Meta<typeof StrategyDetailPage> = {
  title: "Modules/ContextStrategy/StrategyDetailPage",
  component: StrategyDetailPage,
  decorators: [
    withAuth(buildUser({ id: "user-1", display_name: "Alex Morgan" })),
    withRouter(
      `/projects/${PROJECT_ID}/modules/context_strategy/strategies/${STRATEGY_ID}`,
      "/projects/:projectId/modules/context_strategy/strategies/:strategyId"
    ),
    withToast(),
  ],
};
export default meta;

type Story = StoryObj<typeof StrategyDetailPage>;

export const UnderReviewOffersApproveAndSendBack: Story = {
  beforeEach: () => mockDetailApis(strategy()),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("heading", { name: "Lead the regional market" })).toBeInTheDocument());
    await expect(canvas.getByRole("button", { name: "Next step: Active" })).toBeInTheDocument();
    const names = await recordActionNames(canvas, "Strategy");
    await expect(names[0]).toBe("Promote to Active");
    await expect(names).toContain("Send back");
    await expect(currentLifecycleStep(canvasElement)).toBe("Under review");
  },
};

export const DraftOffersPropose: Story = {
  beforeEach: () => mockDetailApis(strategy({ status: "draft" })),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("button", { name: "Next step: Under review" })).toBeInTheDocument());
    const names = await recordActionNames(canvas, "Strategy");
    await expect(names[0]).toBe("Promote to Under review");
    await expect(names).not.toContain("Send back");
  },
};

export const ActiveOffersWithdraw: Story = {
  beforeEach: () => mockDetailApis(strategy({ status: "active", is_locked: true })),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("button", { name: "Strategy actions" })).toBeInTheDocument());
    const names = await recordActionNames(canvas, "Strategy");
    await expect(names).toContain("Withdraw");
    await expect(names).not.toContain("Retire");
    await expect(names.some((name) => name.startsWith("Promote to"))).toBe(false);
    await expect(canvas.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
    await expect(canvas.getByText(/new attachments can no longer be added/)).toBeInTheDocument();
    // The padlock on the locked current step carries the reason.
    await expect(canvas.getAllByRole("img", { name: /^Locked/ }).length).toBeGreaterThan(0);
  },
};

export const WithdrawnShowsTheEndStep: Story = {
  beforeEach: () => mockDetailApis(strategy({ status: "withdrawn", is_locked: true })),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(currentLifecycleStep(canvasElement)).toBe("Withdrawn"));
    await expect(canvas.queryByRole("button", { name: /^Next step/ })).not.toBeInTheDocument();
  },
};

export const SendBackRequiresComment: Story = {
  beforeEach: () => mockDetailApis(strategy()),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "Strategy actions" }));
    await chooseRecordAction(canvas, "Strategy", "Send back");
    const dialog = within(within(document.body).getByRole("dialog", { name: "Send this Strategy back to Draft?" }));
    await expect(dialog.getByRole("button", { name: "Send back" })).toBeDisabled();
    await userEvent.type(dialog.getByLabelText("Send-back comment"), "Needs a stronger market analysis first.");
    await expect(dialog.getByRole("button", { name: "Send back" })).toBeEnabled();
  },
};

export const ApproveStrategy: Story = {
  beforeEach: () => {
    mockDetailApis(strategy());
    spyOn(api, "post").mockImplementation(async (path: string) => {
      if (path.endsWith("/approve")) return strategy({ status: "active" });
      throw new Error(`Unmocked POST: ${path}`);
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "Next step: Active" }));
    await userEvent.click(canvas.getByRole("button", { name: "Next step: Active" }));
    await userEvent.click(within(document.body).getByRole("button", { name: "Promote to Active" }));
    const dialog = within(within(document.body).getByRole("dialog", { name: "Approve this Strategy?" }));
    await userEvent.click(dialog.getByRole("button", { name: "Approve" }));

    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      `/api/v1/projects/${PROJECT_ID}/modules/context_strategy/strategies/${STRATEGY_ID}/approve`,
      { comment: null }
    ));
    await waitFor(() => expect(currentLifecycleStep(canvasElement)).toBe("Active"));
  },
};

export const PromoteFromTheActionsMenuSubmitsADraft: Story = {
  beforeEach: () => {
    mockDetailApis(strategy({ status: "draft" }));
    spyOn(api, "post").mockResolvedValue(strategy({ status: "under_review" }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "Strategy actions" }));
    await chooseRecordAction(canvas, "Strategy", "Promote to Under review");
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      `/api/v1/projects/${PROJECT_ID}/modules/context_strategy/strategies/${STRATEGY_ID}/submit-for-review`,
    ));
    await waitFor(() => expect(currentLifecycleStep(canvasElement)).toBe("Under review"));
  },
};

export const LightTheme: Story = { ...UnderReviewOffersApproveAndSendBack };
export const DarkTheme: Story = { ...UnderReviewOffersApproveAndSendBack, globals: { theme: "dark" } };

/** Links live in the shared Links panel beside the page; the page adds only what is specific to it. */
export const LinksPanelShowsLinks: Story = {
  beforeEach: () => mockDetailApis(strategy()),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("link", { name: "DEC-001 Use Postgres" })).toBeInTheDocument());
    await expect(canvas.getByRole("button", { name: "Supersede another Strategy" })).toBeInTheDocument();
  },
};

/** Every long field of a Strategy is Markdown: formatted on the page, never shown as typed marks. */
export const ShowsItsTextFieldsFormatted: Story = {
  beforeEach: () => mockDetailApis(strategy({
    objective: "Become the **top** provider.", current_state: "- ranked third\n- two products", rationale: "Because of `data`.",
  })),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("heading", { name: "Lead the regional market" })).toBeInTheDocument());
    await expect(canvasElement.querySelector(".markdown-view strong")).toHaveTextContent("top");
    await expect(canvasElement.querySelectorAll(".markdown-view li")).toHaveLength(2);
    await expect(canvasElement.querySelector(".markdown-view code")).toHaveTextContent("data");
    await expect(canvasElement).not.toHaveTextContent("**top**");
  },
};

/** A person who may only read sees the record with no control they may not use, and a padlock on a next step. */
export const AReaderSeesNoControls: Story = {
  beforeEach: () => {
    mockDetailApis(strategy());
    asReader();
  },
  play: async ({ canvasElement }) => {
    await expectReaderPage(canvasElement, { heading: "Lead the regional market", noun: "Strategy", padlockTo: "Active", absent: [/^Supersede/] });
  },
};
