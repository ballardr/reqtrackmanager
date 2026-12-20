import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildGraph, buildGraphNode } from "../../testing/artefactLinksFixtures";
import { buildEndState, buildUser, withAuth, withRouter, withToast } from "../../testing/storybook-helpers";
import { FutureStateDetailPage } from "./FutureStateDetailPage";
import type { FutureState } from "./types";
import { chooseRecordAction, recordActionNames } from "../../testing/recordActions";
import { currentLifecycleStep } from "../../testing/lifecycleTrack";

const PROJECT_ID = "project-1";
const FUTURE_STATE_ID = "future-state-1";

function futureState(overrides: Partial<FutureState> = {}): FutureState {
  return {
    id: FUTURE_STATE_ID, scope: "project", organization_id: null, project_id: PROJECT_ID, unique_code: "FUT-001", creator_id: "user-1",
    is_archived: false, archived_at: null, archived_by: null, title: "Regional #1 by 2028",
    current_state: "We are #3 in the region.", desired_state: "We are #1 in the region.", target_date: "2028-06-30",
    outcomes: "Revenue up 20%.", success_measures: "Market share.", constraints: "Limited hiring budget.",
    assumptions: "Market conditions stay favourable.", status: "under_review", version_number: 2, is_locked: false,
    created_at: "2026-01-10T09:00:00Z", updated_at: "2026-01-10T09:00:00Z",
    ...overrides,
  };
}

const LINKED_DECISION = buildGraphNode({ type: "decision", id: "dec-1", type_label: "Decision", label: "DEC-001 Use Postgres", status: null });

function mockDetailApis(current: FutureState) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/end-state")) {
      return buildEndState({
        state: current.status, kind: current.status === "withdrawn" ? "withdrawn" : "approved",
        can_withdraw: current.status === "approved" || current.status === "active",
        can_reinstate: current.status === "withdrawn", can_restart: current.status === "withdrawn",
      });
    }
    if (path.endsWith(`/future-states/${FUTURE_STATE_ID}`)) return current;
    if (path.endsWith("/versions")) return [];
    if (path.includes("/comments")) return [];
    if (path.includes("/files")) return [];
    if (path.includes("/artefacts/future_state/") && path.includes("/link-graph")) return buildGraph([[LINKED_DECISION]]);
    if (path.endsWith("/requirements")) return [];
    throw new Error(`Unmocked GET: ${path}`);
  });
}

/** A routed page: stories go through `withRouter`/`withAuth` rather than passing props, as in `StrategyDetailPage.stories.tsx`. */
const meta: Meta<typeof FutureStateDetailPage> = {
  title: "Modules/ContextStrategy/FutureStateDetailPage",
  component: FutureStateDetailPage,
  decorators: [
    withAuth(buildUser({ id: "user-1", display_name: "Alex Morgan" })),
    withRouter(
      `/projects/${PROJECT_ID}/modules/context_strategy/future-states/${FUTURE_STATE_ID}`,
      "/projects/:projectId/modules/context_strategy/future-states/:futureStateId"
    ),
    withToast(),
  ],
};
export default meta;

type Story = StoryObj<typeof FutureStateDetailPage>;

export const UnderReviewOffersApproveAndSendBack: Story = {
  beforeEach: () => mockDetailApis(futureState()),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("heading", { name: "Regional #1 by 2028" })).toBeInTheDocument());
    await expect(canvas.getByRole("button", { name: "Next step: Approved" })).toBeInTheDocument();
    const names = await recordActionNames(canvas, "Future State");
    await expect(names[0]).toBe("Promote to Approved");
    await expect(names).toContain("Send back");
    await expect(currentLifecycleStep(canvasElement)).toBe("Under review");
    await expect(canvas.getByText(/Target date 2028-06-30/)).toBeInTheDocument();
  },
};

export const DraftOffersPropose: Story = {
  beforeEach: () => mockDetailApis(futureState({ status: "draft" })),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("button", { name: "Next step: Proposed" })).toBeInTheDocument());
    const names = await recordActionNames(canvas, "Future State");
    await expect(names[0]).toBe("Promote to Proposed");
    await expect(names).not.toContain("Send back");
  },
};

export const ActiveOffersWithdraw: Story = {
  beforeEach: () => mockDetailApis(futureState({ status: "active", is_locked: true })),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("button", { name: "Future State actions" })).toBeInTheDocument());
    const names = await recordActionNames(canvas, "Future State");
    await expect(names).toContain("Withdraw");
    await expect(names).not.toContain("Retire");
    await expect(names.some((name) => name.startsWith("Promote to"))).toBe(false);
    await expect(canvas.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
    await expect(canvas.getByText(/new attachments can no longer be added/)).toBeInTheDocument();
    await expect(canvas.getAllByRole("img", { name: /^Locked/ }).length).toBeGreaterThan(0);
  },
};

export const WithdrawnShowsTheEndStep: Story = {
  beforeEach: () => mockDetailApis(futureState({ status: "withdrawn", is_locked: true })),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(currentLifecycleStep(canvasElement)).toBe("Withdrawn"));
    await expect(canvas.queryByRole("button", { name: /^Next step/ })).not.toBeInTheDocument();
  },
};

export const NoTargetDateOmitsPrefix: Story = {
  beforeEach: () => mockDetailApis(futureState({ target_date: null })),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("heading", { name: "Regional #1 by 2028" })).toBeInTheDocument());
    await expect(canvas.queryByText(/Target date/)).not.toBeInTheDocument();
  },
};

export const SendBackRequiresComment: Story = {
  beforeEach: () => mockDetailApis(futureState()),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "Future State actions" }));
    await chooseRecordAction(canvas, "Future State", "Send back");
    const dialog = within(within(document.body).getByRole("dialog", { name: "Send this Future State back to Draft?" }));
    await expect(dialog.getByRole("button", { name: "Send back" })).toBeDisabled();
    await userEvent.type(dialog.getByLabelText("Send-back comment"), "Needs a firmer target date first.");
    await expect(dialog.getByRole("button", { name: "Send back" })).toBeEnabled();
  },
};

export const ApproveFutureState: Story = {
  beforeEach: () => {
    mockDetailApis(futureState());
    spyOn(api, "post").mockImplementation(async (path: string) => {
      if (path.endsWith("/approve")) return futureState({ status: "approved" });
      throw new Error(`Unmocked POST: ${path}`);
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "Next step: Approved" }));
    await userEvent.click(canvas.getByRole("button", { name: "Next step: Approved" }));
    await userEvent.click(within(document.body).getByRole("button", { name: "Promote to Approved" }));
    const dialog = within(within(document.body).getByRole("dialog", { name: "Approve this Future State?" }));
    await userEvent.click(dialog.getByRole("button", { name: "Approve" }));

    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      `/api/v1/projects/${PROJECT_ID}/modules/context_strategy/future-states/${FUTURE_STATE_ID}/approve`,
      { comment: null }
    ));
    await waitFor(() => expect(currentLifecycleStep(canvasElement)).toBe("Approved"));
  },
};

export const PromoteFromTheActionsMenuProposesADraft: Story = {
  beforeEach: () => {
    mockDetailApis(futureState({ status: "draft" }));
    spyOn(api, "post").mockResolvedValue(futureState({ status: "proposed" }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "Future State actions" }));
    await chooseRecordAction(canvas, "Future State", "Promote to Proposed");
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      `/api/v1/projects/${PROJECT_ID}/modules/context_strategy/future-states/${FUTURE_STATE_ID}/propose`,
    ));
    await waitFor(() => expect(currentLifecycleStep(canvasElement)).toBe("Proposed"));
  },
};

export const LightTheme: Story = { ...UnderReviewOffersApproveAndSendBack };
export const DarkTheme: Story = { ...UnderReviewOffersApproveAndSendBack, globals: { theme: "dark" } };

/** Links live in the shared Links panel beside the page; the page adds only what is specific to it. */
export const LinksPanelShowsLinks: Story = {
  beforeEach: () => mockDetailApis(futureState()),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("link", { name: "DEC-001 Use Postgres" })).toBeInTheDocument());
    await expect(canvas.getByRole("button", { name: "Supersede another Future State" })).toBeInTheDocument();
  },
};
