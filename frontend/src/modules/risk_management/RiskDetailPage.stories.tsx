import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildGraph, buildGraphNode } from "../../testing/artefactLinksFixtures";
import { buildUser, withAuth, withRouter, withToast } from "../../testing/storybook-helpers";
import { buildReview, buildRisk, buildRiskScheme, buildTreatment, ORG_USERS, PROJECT_ID, RISK_ID, RISK_TYPES } from "./riskFixtures";
import { RiskDetailPage } from "./RiskDetailPage";
import type { Risk, RiskVersion } from "./types";
import { chooseRecordAction, recordActionNames } from "../../testing/recordActions";
import { answerRecordAccess, asReader } from "../../testing/recordAccessFixtures";
import { expectReaderPage } from "../../testing/readerView";

const BASE = `/api/v1/projects/${PROJECT_ID}/modules/risk_management/risks/${RISK_ID}`;

const LINKED = buildGraphNode({ type: "requirement", id: "req-1", type_label: "Requirement", label: "REQ-001 Dual-source the firmware", status: null });

function version(n: number, overrides: Partial<RiskVersion> = {}): RiskVersion {
  return {
    id: `v${n}`, risk_id: RISK_ID, version_number: n, valid_from: `2026-01-1${n}T09:00:00Z`, valid_to: null,
    title: "Supplier firmware may be late", statement: "", cause: "", risk_event: "", consequence: "", project_type_id: "rt-2",
    treatment_strategy: "mitigate", acceptance_criteria: "",
    inherent_likelihood_level_id: "lik-4", inherent_consequence_level_id: "con-4", inherent_detectability_level_id: null,
    residual_likelihood_level_id: null, residual_consequence_level_id: null, residual_detectability_level_id: null,
    status: "assessed", owner: { type: "user", id: "user-1", label: "Alex Morgan", member_count: null, exists: true }, review_date: null, change_note: "", created_by: "user-1", created_at: "2026-01-10T09:00:00Z",
    ...overrides,
  };
}

function mockApis(current: Risk) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    const access = answerRecordAccess(path);
    if (access) return access;
    if (path === BASE) return current;
    if (path.endsWith("/versions")) return [version(1, { status: "identified", change_note: "Initial" }), version(2)];
    if (path.endsWith("/treatments")) return { items: [buildTreatment()], hidden_count: 0, effective_count: 0, needs_reassessment_count: 0 };
    if (path.endsWith("/reviews")) return [buildReview()];
    if (path.includes("/scoring-schemes/risk")) return buildRiskScheme();
    if (path.includes("/risk-types")) return RISK_TYPES;
    if (path.endsWith("/comments") || path.endsWith("/files")) return [];
    if (path.includes(`/artefacts/risk/${RISK_ID}/link-graph`)) return buildGraph([[LINKED]]);
    if (path.includes("/users")) return ORG_USERS;
    if (path.endsWith("/groups")) return [];
    if (path.endsWith(`/projects/${PROJECT_ID}`)) return { id: PROJECT_ID, organization_id: "org-1" };
    throw new Error(`Unmocked GET: ${path}`);
  });
}

const meta: Meta<typeof RiskDetailPage> = {
  title: "Modules/RiskManagement/RiskDetailPage",
  component: RiskDetailPage,
  decorators: [
    withAuth(buildUser({ id: "user-1", display_name: "Alex Morgan" })),
    withRouter(`/projects/${PROJECT_ID}/modules/risk_management/risks/${RISK_ID}`, "/projects/:projectId/modules/risk_management/risks/:riskId"),
    withToast(),
  ],
};
export default meta;

type Story = StoryObj<typeof RiskDetailPage>;

export const ShowsFieldsRatingsTreatmentsReviewsAndHistory: Story = {
  beforeEach: () => mockApis(buildRisk()),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("heading", { name: "Supplier firmware may be late" })).toBeInTheDocument());
    await expect(canvas.getByText("RSK-001")).toBeInTheDocument();
    await expect(canvas.getAllByText("Assessed").length).toBeGreaterThan(0);
    await expect(canvas.getAllByText("Likely × Major").length).toBeGreaterThan(0);
    await expect(canvas.getByText("No effective treatment")).toBeInTheDocument();
    await expect(await canvas.findByRole("table", { name: "Treatment links" })).toBeInTheDocument();
    await expect(await canvas.findByText("Supplier confirmed the date.")).toBeInTheDocument();
    await expect(await canvas.findByRole("heading", { name: "Versions" })).toBeInTheDocument();
    // Once in the treatments table, once in the Links panel.
    await waitFor(() => expect(canvas.getAllByRole("link", { name: "REQ-001 Dual-source the firmware" })).toHaveLength(2));
    await expect(canvas.getByText("Risk matrix: inherent and residual rating")).toBeInTheDocument();
  },
};

export const OverdueAndEndedAreFlagged: Story = {
  beforeEach: () => mockApis(buildRisk({ is_review_overdue: true, status: "abandoned", allowed_next_statuses: [] })),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Review overdue")).toHaveClass("badge--danger"));
    await expect(canvas.getAllByText("Abandoned").length).toBeGreaterThan(0);
    await expect(canvas.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
  },
};

/** Promote opens the comment dialog for the next step; the move is posted with the comment. */
export const PromotePostsTheTransition: Story = {
  beforeEach: () => {
    mockApis(buildRisk());
    spyOn(api, "post").mockResolvedValue(buildRisk({ status: "treatment_planned", allowed_next_statuses: ["treatment_in_progress"] }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("listitem", { current: "step" })).toHaveTextContent("Assessed");
    await userEvent.click(canvas.getByRole("button", { name: "Next step: Treatment planned" }));
    await userEvent.click(await within(document.body).findByRole("button", { name: "Promote to Treatment planned" }));
    const dialog = within(within(document.body).getByRole("dialog", { name: "Move RSK-001 to Treatment planned" }));
    await userEvent.click(dialog.getByRole("button", { name: "Move to Treatment planned" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${BASE}/transition`, { status: "treatment_planned", comment: "" }));
    await waitFor(() => expect(canvas.getAllByText("Treatment planned").length).toBeGreaterThan(0));
  },
};

/** Every other allowed move is a row of the actions menu (the backward and outcome moves), not a button. */
export const OtherMovesAreMenuRows: Story = {
  beforeEach: () => {
    mockApis(buildRisk({ status: "treatment_planned", allowed_next_statuses: ["assessed", "treatment_in_progress", "accepted", "rejected"] }));
    spyOn(api, "post").mockResolvedValue(buildRisk({ status: "rejected", allowed_next_statuses: ["identified", "completed"] }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("heading", { name: "Supplier firmware may be late" })).toBeInTheDocument());
    await expect(await recordActionNames(canvas, "Risk")).toEqual([
      "Promote to Treatment in progress", "Copy", "Return to Assessed", "Mark as Accepted", "Mark as Rejected",
    ]);
    await chooseRecordAction(canvas, "Risk", "Mark as Rejected");
    const dialog = within(within(document.body).getByRole("dialog", { name: "Move RSK-001 to Rejected" }));
    await userEvent.click(dialog.getByRole("button", { name: "Move to Rejected" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${BASE}/transition`, { status: "rejected", comment: "" }));
    // The outcome is the one branch step while current, and offers Close as the next move.
    await waitFor(() => expect(canvas.getByRole("listitem", { current: "step" })).toHaveTextContent("Rejected"));
    await expect(canvas.getByRole("button", { name: "Next step: Completed" })).toBeInTheDocument();
  },
};

/** An accepted risk shows the padlock on its step, with why. */
export const AcceptedStepIsLocked: Story = {
  beforeEach: () => mockApis(buildRisk({ status: "accepted", allowed_next_statuses: ["assessed", "completed"] })),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("img", { name: /Locked: the rating, acceptance criteria/ })).toBeInTheDocument();
  },
};

/** An abandoned risk offers no move. */
export const AbandonedRiskOffersNoMove: Story = {
  beforeEach: () => mockApis(buildRisk({ status: "abandoned", allowed_next_statuses: [] })),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("heading", { name: "Supplier firmware may be late" })).toBeInTheDocument());
    await expect(canvas.queryByRole("button", { name: /Next step/ })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
  },
};

/** Only the changed fields are sent, with the change note; an edit that changes nothing sends nothing. */
export const EditSendsOnlyChangedFields: Story = {
  beforeEach: () => {
    mockApis(buildRisk());
    spyOn(api, "put").mockResolvedValue(buildRisk({ title: "Supplier firmware will be late", version_number: 3 }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Edit" }));
    const dialog = within(within(document.body).getByRole("dialog", { name: "Edit RSK-001" }));
    const title = dialog.getByLabelText("Risk title");
    await userEvent.clear(title);
    await userEvent.type(title, "Supplier firmware will be late");
    await userEvent.type(dialog.getByLabelText("Change note"), "Wording");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(BASE, { title: "Supplier firmware will be late", change_note: "Wording" }));
  },
};

export const EditWithNoChangeSendsNothing: Story = {
  beforeEach: () => {
    mockApis(buildRisk());
    spyOn(api, "put").mockResolvedValue(buildRisk());
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Edit" }));
    await userEvent.click(within(within(document.body).getByRole("dialog")).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(canvas.queryByRole("dialog")).not.toBeInTheDocument());
    await expect(api.put).not.toHaveBeenCalled();
  },
};

export const MissingRiskShowsAnError: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith(`/projects/${PROJECT_ID}`)) return { id: PROJECT_ID, organization_id: "org-1" };
      if (path.includes("/users")) return ORG_USERS;
      if (path.includes("/risk-types")) return RISK_TYPES;
      if (path.includes("/scoring-schemes")) return buildRiskScheme();
      throw new Error("not found");
    });
  },
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getByText(/could not be found|not found/i)).toBeInTheDocument());
  },
};

export const DarkTheme: Story = { ...ShowsFieldsRatingsTreatmentsReviewsAndHistory, globals: { theme: "dark" } };

/** Every long field of a Risk is Markdown: formatted on the page, never shown as typed marks. */
export const ShowsItsTextFieldsFormatted: Story = {
  beforeEach: () => mockApis(buildRisk({
    statement: "The **supplier** may deliver late.", cause: "- no second source\n- long lead time", risk_event: "Delivery slips.",
    // phase-wording-ok: table content typed into a Markdown field
    consequence: "| Phase | Slip |\n| --- | --- |\n| Test | 3 weeks |", acceptance_criteria: "Accepted when:\n\n1. dates agreed\n2. buffer held",
  })),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("heading", { name: "Supplier firmware may be late" })).toBeInTheDocument());
    await expect(canvasElement.querySelector(".markdown-view strong")).toHaveTextContent("supplier");
    await expect(canvas.getByText("no second source").closest("li")).not.toBeNull();
    await expect(canvas.getByRole("cell", { name: "3 weeks" })).toBeInTheDocument();
    await expect(canvasElement.querySelector(".markdown-view ol")).toHaveTextContent("buffer held");
    await expect(canvasElement).not.toHaveTextContent("**supplier**");
  },
};

/** A person who may only read sees the record with no control they may not use, and a padlock on a next step. */
export const AReaderSeesNoControls: Story = {
  beforeEach: () => {
    mockApis(buildRisk());
    asReader();
  },
  play: async ({ canvasElement }) => {
    await expectReaderPage(canvasElement, { heading: "Supplier firmware may be late", noun: "Risk", padlockTo: "Treatment planned", absent: [/review/i] });
  },
};

/** A person who may only accept a Risk is offered that move; the next step carries the padlock. */
export const AnAccepterIsOfferedAcceptanceOnly: Story = {
  beforeEach: () => {
    mockApis(buildRisk({ status: "treatment_planned", allowed_next_statuses: ["assessed", "treatment_in_progress", "accepted", "rejected"] }));
    asReader({ rights: ["accept"] });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("img", { name: /You do not have permission to promote this record to Treatment in progress/ })).toBeInTheDocument();
    await expect(await recordActionNames(canvas, "Risk")).toEqual(["Mark as Accepted"]);
    await expect(canvas.queryByRole("button", { name: "Edit" })).toBeNull();
  },
};
