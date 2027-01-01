import type { Meta, StoryObj } from "@storybook/react-vite";
import type { ProjectLifecycle } from "../../api/lifecycles";
import { buildDecisionLifecycle, buildProjectLifecycles, DECISION_SKIPS } from "../../testing/lifecycleFixtures";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import type { OrgUser, Principal } from "../../api/types";
import { api } from "../../api/client";
import { buildGraph, buildGraphNode } from "../../testing/artefactLinksFixtures";
import { buildUser, withAuth, withRouter, withToast } from "../../testing/storybook-helpers";
import { chooseRecordAction, recordActionNames } from "../../testing/recordActions";
import { DecisionDetailPage } from "./DecisionDetailPage";
import { DECISION_TYPES } from "./decisionTypeFixtures";
import type { Decision } from "./types";

const PROJECT_ID = "project-1";
const DECISION_ID = "decision-1";

const ORG_USERS: OrgUser[] = [
  {
    user_id: "user-1", email: "alex@example.com", display_name: "Alex Morgan", is_active: true, is_archived: false,
    roles: ["member"], display_name_locked: false, last_login_at: null, is_2fa_enabled: false, module_roles: [], custom_roles: [],
  },
];

const USER_ALEX: Principal = { type: "user", id: "user-1", label: "Alex Morgan", member_count: null, exists: true };
const GROUP_PLATFORM: Principal = {
  type: "org_group", id: "group-1", label: "Platform Architecture", member_count: 3, exists: true,
};

function decision(overrides: Partial<Decision> = {}): Decision {
  return {
    id: DECISION_ID, project_id: PROJECT_ID, unique_code: "DEC-001", title: "Adopt PostgreSQL for the new service",
    decision_statement: "Use PostgreSQL as the backing store for the billing service.", decision_type_id: "dt-1", decision_type_name: "Architecture",
    status: "under_review", decision_date: "2026-02-01", decision_maker: USER_ALEX, owner: GROUP_PLATFORM,
    context: "The legacy MySQL cluster is nearing end of life.", options_considered: "PostgreSQL, MySQL 8, CockroachDB.",
    chosen_option: "PostgreSQL", rationale: "Best fit for our existing operational tooling.", consequences: null,
    assumptions: null, constraints: null, document: null, creator_id: "user-1", is_locked: false, created_at: "2026-01-10T09:00:00Z", updated_at: "2026-01-10T09:00:00Z",
    ...overrides,
  };
}

const LINKED_REQUIREMENT = buildGraphNode({
  type: "requirement", id: "req-1", type_label: "Requirement", label: "REQ-001 Remote diagnostics", status: null,
});

function mockDetailApis(current: Decision, lifecycle?: ProjectLifecycle, rights: string[] = ["edit", "submit", "approve"]) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (lifecycle && path === `/api/v1/projects/${PROJECT_ID}/lifecycles`) return buildProjectLifecycles([lifecycle]);
    if (path.endsWith(`/decisions/${DECISION_ID}`)) return current;
    if (path.endsWith(`/artefacts/decision/${DECISION_ID}/rights`)) return { rights };
    if (path.includes("/decision-types")) return DECISION_TYPES;
    if (path.endsWith(`/decisions/${DECISION_ID}/comparisons`)) return [];
    if (path.includes("/comments")) return [];
    if (path.includes("/files")) return [];
    if (path.includes(`/artefacts/decision/${DECISION_ID}/link-graph`)) return buildGraph([[LINKED_REQUIREMENT]]);
    if (path.split("?")[0].endsWith("/modules/decisions")) return [current, decision({ id: "decision-0", unique_code: "DEC-000", title: "Use MySQL" })];
    if (path.endsWith("/approval-advisories")) return [];
    if (path.endsWith(`/projects/${PROJECT_ID}`)) return { id: PROJECT_ID, organization_id: "org-1" };
    if (path.includes("/users")) return ORG_USERS;
    throw new Error(`Unmocked GET: ${path}`);
  });
}

/** A routed page: stories go through `withRouter`/`withAuth` rather than passing props. */
const meta: Meta<typeof DecisionDetailPage> = {
  title: "Modules/Decisions/DecisionDetailPage",
  component: DecisionDetailPage,
  decorators: [
    withAuth(buildUser({ id: "user-1", display_name: "Alex Morgan" })),
    withRouter(`/projects/${PROJECT_ID}/modules/decisions/${DECISION_ID}`, "/projects/:projectId/modules/decisions/:decisionId"),
    withToast(),
  ],
};
export default meta;

type Story = StoryObj<typeof DecisionDetailPage>;

export const UnderReviewShowsPromoteToApprovedAndReject: Story = {
  beforeEach: () => mockDetailApis(decision()),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Adopt PostgreSQL for the new service")).toBeInTheDocument());
    await expect(canvas.getByRole("listitem", { current: "step" })).toHaveTextContent("Under review");
    await expect(canvas.getByRole("button", { name: "Next step: Approved" })).toBeInTheDocument();
    await expect(await recordActionNames(canvas, "Decision")).toEqual(["Promote to Approved", "Reject"]);
    // Owner (a group, with its kind and size) and decision maker (a user) are shown.
    await expect(canvas.getByText("Platform Architecture")).toBeInTheDocument();
    await expect(canvas.getByText("Organisation group, 3 members")).toBeInTheDocument();
    await expect(canvas.getByText("Alex Morgan")).toBeInTheDocument();
  },
};

/** A reader with no right to the Decision sees it with a padlock on the next step, and no control they may not use. */
export const ReaderSeesAPadlock: Story = {
  beforeEach: () => mockDetailApis(decision(), undefined, []),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("img", { name: /You do not have permission to promote this record to Approved/ })).toBeInTheDocument();
    for (const name of [/^Next step/, /^Edit/, "Decision actions", "Supersede another Decision", "Attach a file"]) {
      await expect(canvas.queryByRole("button", { name })).not.toBeInTheDocument();
    }
  },
};

/** An approver who may not edit approves or rejects, and edits nothing. */
export const ApproverApprovesAndRejects: Story = {
  beforeEach: () => mockDetailApis(decision(), undefined, ["approve"]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("button", { name: "Next step: Approved" })).toBeInTheDocument();
    await expect(await recordActionNames(canvas, "Decision")).toEqual(["Promote to Approved", "Reject"]);
    await expect(canvas.queryByRole("button", { name: /^Edit/ })).not.toBeInTheDocument();
  },
};

/** Skipping to Approved passes Under review, so it needs the right to both; an approver who may not submit is not offered it. */
export const SkipNeedsTheRightToEveryStep: Story = {
  beforeEach: () => mockDetailApis(decision({ status: "draft" }), buildDecisionLifecycle({ skip_transitions: DECISION_SKIPS }), ["approve"]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("img", { name: /You do not have permission to promote this record to Under review/ })).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Skip to Approved" })).not.toBeInTheDocument();
  },
};

const DOCUMENT = "## Failover\n\n```mermaid\nflowchart LR\n  A[Active] --> B[Standby]\n```\n\n| Option | Cost |\n|---|---|\n| Dual | Moderate |";

/** The text fields and the long-form document are Markdown: formatted, with a table and a diagram. */
export const ShowsMarkdownAndTheDocument: Story = {
  beforeEach: () => mockDetailApis(decision({ rationale: "It is **cheaper** to run.", document: DOCUMENT })),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("cheaper").tagName).toBe("STRONG"));
    const card = within(canvas.getByRole("region", { name: "Document" }));
    await expect(card.getByRole("heading", { level: 4, name: "Failover" })).toBeInTheDocument();
    await expect(card.getByRole("cell", { name: "Moderate" })).toBeInTheDocument();
    // The diagram is drawn as an image with a text alternative.
    await waitFor(() => expect(card.getByRole("img")).toBeInTheDocument(), { timeout: 15000 });
  },
};

/** A Decision with no document has no Document card. */
export const NoDocumentNoCard: Story = {
  beforeEach: () => mockDetailApis(decision()),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Adopt PostgreSQL for the new service")).toBeInTheDocument());
    await expect(canvas.queryByRole("region", { name: "Document" })).not.toBeInTheDocument();
  },
};

/** With Under review turned off, Draft promotes straight to Approved through the approval dialog. */
export const ReviewStepsTurnedOffPromoteDraftToApproved: Story = {
  beforeEach: () => mockDetailApis(
    decision({ status: "draft" }),
    buildDecisionLifecycle({
      disabled: ["under_review"], own_disabled: ["under_review"], source: "project",
      transitions: { draft: ["approved", "rejected"], approved: ["withdrawn"] },
    }),
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Next step: Approved" }));
    await expect(await within(document.body).findByRole("button", { name: "Promote to Approved" })).toBeInTheDocument();
    await expect(canvas.queryByText("Under review")).not.toBeInTheDocument();
  },
};

/** A project that allows it offers Skip steps: a Draft goes to Approved by the approver, the steps in between named. */
export const SkipStepsMovesDraftToApproved: Story = {
  beforeEach: () => {
    mockDetailApis(decision({ status: "draft" }), buildDecisionLifecycle({ skip_transitions: DECISION_SKIPS }));
    spyOn(api, "post").mockImplementation(async (path: string) => {
      if (path.endsWith("/approve")) return decision({ status: "approved", is_locked: true });
      throw new Error(`Unmocked POST: ${path}`);
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "Decision actions" }));
    await chooseRecordAction(canvas, "Decision", "Skip steps…");
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Skip steps of this Decision" }));
    const select = dialog.getByRole("combobox", { name: /Move to/ });
    await expect(within(select).getByRole("option", { name: "Approved (skips Under review)" })).toBeInTheDocument();
    await userEvent.selectOptions(select, "approved");
    await userEvent.type(dialog.getByLabelText(/Reason/), "Agreed in the design review");
    await userEvent.click(dialog.getByRole("button", { name: "Skip steps" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      `/api/v1/projects/${PROJECT_ID}/modules/decisions/${DECISION_ID}/approve`, { comment: null },
    ));
    await waitFor(() => expect(canvas.getByRole("listitem", { current: "step" })).toHaveTextContent("Approved"));
  },
};

/** Draft promotes to Under review with no dialog. */
export const DraftPromotesToUnderReview: Story = {
  beforeEach: () => {
    mockDetailApis(decision({ status: "draft" }));
    spyOn(api, "post").mockImplementation(async (path: string) => {
      if (path.endsWith("/submit-for-review")) return decision({ status: "under_review" });
      throw new Error(`Unmocked POST: ${path}`);
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Next step: Under review" }));
    await userEvent.click(await within(document.body).findByRole("button", { name: "Promote to Under review" }));
    await waitFor(() => expect(canvas.getByRole("listitem", { current: "step" })).toHaveTextContent("Under review"));
  },
};

export const ApprovedIsLockedAndUnEditable: Story = {
  beforeEach: () => mockDetailApis(decision({ status: "approved", is_locked: true })),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Adopt PostgreSQL for the new service")).toBeInTheDocument());
    await expect(canvas.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
    await expect(canvas.getByRole("img", { name: /Locked: approved and withdrawn/ })).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: /Next step/ })).not.toBeInTheDocument();
    await expect(canvas.getByText(/new attachments can no longer be added/)).toBeInTheDocument();
  },
};

export const RejectRequiresComment: Story = {
  beforeEach: () => mockDetailApis(decision()),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "Decision actions" }));
    await chooseRecordAction(canvas, "Decision", "Reject");
    const dialog = within(within(document.body).getByRole("dialog", { name: "Reject this Decision?" }));
    await expect(dialog.getByRole("button", { name: "Reject" })).toBeDisabled();
    await userEvent.type(dialog.getByLabelText("Rejection comment"), "Needs a cost comparison first.");
    await expect(dialog.getByRole("button", { name: "Reject" })).toBeEnabled();
  },
};

export const ApproveDecision: Story = {
  beforeEach: () => {
    mockDetailApis(decision());
    spyOn(api, "post").mockImplementation(async (path: string) => {
      if (path.endsWith("/approve")) return decision({ status: "approved", is_locked: true });
      throw new Error(`Unmocked POST: ${path}`);
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Next step: Approved" }));
    await userEvent.click(await within(document.body).findByRole("button", { name: "Promote to Approved" }));
    const dialog = within(within(document.body).getByRole("dialog", { name: "Approve this Decision?" }));
    await userEvent.click(dialog.getByRole("button", { name: "Approve" }));

    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      `/api/v1/projects/${PROJECT_ID}/modules/decisions/${DECISION_ID}/approve`,
      { comment: null }
    ));
    await waitFor(() => expect(canvas.getByRole("listitem", { current: "step" })).toHaveTextContent("Approved"));
  },
};

const ADVISORY = "MCA-001 Which database? is concluded and has not been approved.";

/** Serves one approval advisory for the Decision. */
function mockAdvisory() {
  const base = spyOn(api, "get").getMockImplementation();
  spyOn(api, "get").mockImplementation(async (path: string) => (
    path.endsWith(`/artefacts/decision/${DECISION_ID}/approval-advisories`)
      ? [{ code: "comparison_not_approved", text: ADVISORY, record_type: "options_comparison", record_id: "mca-1", project_id: PROJECT_ID }]
      : base?.(path)
  ));
}

/** An approver is told that a linked comparison has not been approved, and may approve all the same. */
export const ApprovalShowsAdvisoriesAndStaysAvailable: Story = {
  beforeEach: () => { mockDetailApis(decision()); mockAdvisory(); },
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: "Next step: Approved" }));
    await expect(api.get).not.toHaveBeenCalledWith(expect.stringContaining("approval-advisories"));
    await userEvent.click(await within(document.body).findByRole("button", { name: "Promote to Approved" }));
    const dialog = within(within(document.body).getByRole("dialog", { name: "Approve this Decision?" }));
    await expect(await dialog.findByRole("status", { name: "Before you approve" })).toHaveTextContent(ADVISORY);
    await expect(dialog.getByRole("button", { name: "Approve" })).toBeEnabled();
  },
};

/** Skipping steps to Approved is an approval too, so its dialog says the same. */
export const SkipToApprovedShowsAdvisories: Story = {
  beforeEach: () => {
    mockDetailApis(decision({ status: "draft" }), buildDecisionLifecycle({ skip_transitions: DECISION_SKIPS }));
    mockAdvisory();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => canvas.getByRole("button", { name: "Decision actions" }));
    await chooseRecordAction(canvas, "Decision", "Skip steps…");
    await expect(await within(document.body).findByRole("status", { name: "Before you approve" })).toHaveTextContent(ADVISORY);
  },
};

/** A comment's author deletes it after a confirmation; the request goes to the comment's own address. */
export const DeletesOwnCommentAfterConfirmation: Story = {
  beforeEach: () => {
    mockDetailApis(decision());
    const base = spyOn(api, "get").getMockImplementation();
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.includes("/comments")) {
        return [{
          id: "comment-1", decision_id: DECISION_ID, author_id: "user-1", author_display_name: "Alex Morgan", body: "Check the licence.",
          created_at: "2026-02-02T10:00:00Z", edited_at: null, attachments: [], can_delete: true,
        }];
      }
      return base!(path);
    });
    spyOn(api, "delete").mockImplementation(async () => undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Delete comment" }));
    await userEvent.click(within(await within(document.body).findByRole("dialog", { name: "Delete comment" })).getByRole("button", { name: "Delete comment" }));
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith(
      `/api/v1/projects/${PROJECT_ID}/modules/decisions/${DECISION_ID}/comments/comment-1`,
    ));
    await waitFor(() => expect(canvas.queryByText("Check the licence.")).toBeNull());
  },
};

/** Links live in the shared Links panel beside the page; supersession is the dedicated action
 * the page adds to it (it also marks the other Decision Superseded, so it is not a general link). */
export const LinksPanelShowsLinksAndOffersSupersede: Story = {
  beforeEach: () => {
    mockDetailApis(decision());
    spyOn(api, "post").mockResolvedValue({});
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("link", { name: "REQ-001 Remote diagnostics" })).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "Supersede another Decision" }));
    const dialog = within(within(document.body).getByRole("dialog", { name: "Supersede another Decision" }));
    await dialog.findByRole("option", { name: "DEC-000 — Use MySQL" });
    await userEvent.selectOptions(dialog.getByLabelText("Decision"), "decision-0");
    await userEvent.click(dialog.getByRole("button", { name: "Supersede" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      `/api/v1/projects/${PROJECT_ID}/modules/decisions/${DECISION_ID}/supersessions`,
      { old_decision_id: "decision-0" }
    ));
  },
};

export const LightTheme: Story = { ...UnderReviewShowsPromoteToApprovedAndReject };
export const DarkTheme: Story = { ...UnderReviewShowsPromoteToApprovedAndReject, globals: { theme: "dark" } };
