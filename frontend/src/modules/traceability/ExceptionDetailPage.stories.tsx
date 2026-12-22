import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildApprovalStatus } from "../../testing/approvalSeparationFixtures";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { ExceptionDetailPage } from "./ExceptionDetailPage";
import { buildException, EXCEPTION_PROJECT_ID } from "./exceptionFixtures";
import type { ExceptionDetail } from "./types";

const BASE = `/api/v1/projects/${EXCEPTION_PROJECT_ID}/modules/traceability/exceptions/tex-1`;

function mockApis(current: ExceptionDetail, selfApproved = false) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path === BASE) return current;
    if (path.includes("/approval-separation/status/traceability_exception/")) {
      return buildApprovalStatus({ self_approved: selfApproved, approved_by_name: selfApproved ? "Alex Morgan" : null });
    }
    if (path.endsWith(`/projects/${EXCEPTION_PROJECT_ID}`)) return { id: EXCEPTION_PROJECT_ID, organization_id: "org-1" };
    if (path.endsWith("/comments") || path.endsWith("/files")) return [];
    throw new Error(`Unmocked GET: ${path}`);
  });
}

const meta: Meta<typeof ExceptionDetailPage> = {
  title: "Modules/Traceability/ExceptionDetailPage",
  component: ExceptionDetailPage,
  decorators: [
    withStatefulAuth(buildUser({ id: "user-1", display_name: "Alex Morgan", ui_preferences: {} })),
    withRouter(
      `/projects/${EXCEPTION_PROJECT_ID}/modules/traceability/exceptions/tex-1`,
      "/projects/:projectId/modules/traceability/exceptions/:exceptionId",
    ),
    withToast(),
  ],
};
export default meta;

type Story = StoryObj<typeof ExceptionDetailPage>;

/** The record, rule, reason, cover, people, dates and decision, with no control for a person who may not act. */
export const ShowsAnApprovedException: Story = {
  beforeEach: () => { mockApis(buildException()); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("heading", { name: "Exception to Requirements are verified" })).toBeInTheDocument());
    await expect(canvas.getByText("TEX-001")).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: "SW-PERF-001 Respond within one second" })).toHaveAttribute(
      "href", `/projects/${EXCEPTION_PROJECT_ID}/requirements/req-1`,
    );
    await expect(canvas.getAllByText("Covering").length).toBeGreaterThan(0);
    await expect(canvas.getByText("2027-06-30")).toBeInTheDocument();
    await expect(canvas.getByText("Accepted for this release.")).toBeInTheDocument();
    await expect(canvas.getByText(/Sam Whitfield/)).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: /Approve|Reject|Cancel request|Next step/ })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("region", { name: "Links" })).not.toBeInTheDocument();
  },
};

/** An approval given by the person who submitted the exception is marked on the record. */
export const MarksASelfApproval: Story = {
  beforeEach: () => { mockApis(buildException(), true); },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("Self-approved")).toBeInTheDocument();
  },
};

/** A changed rule, an enforced one and a removed record are each stated. */
export const FlagsWhatNeedsAttention: Story = {
  beforeEach: () => {
    mockApis(buildException({
      rule_changed: true, needs_organisation_approval: true, covers: false, no_cover_reason: "needs_organisation_approval",
      record: { artefact_type: "requirement", artefact_type_label: "Requirement", id: "req-1", code: "", label: "", removed: true },
    }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Rule changed since approval")).toHaveClass("badge--warning");
    await expect(canvas.getAllByText("Needs organisation approval").length).toBeGreaterThan(0);
    await expect(canvas.getByText(/only an organisation-level approver/)).toBeInTheDocument();
    await expect(canvas.getByText("Removed record")).toBeInTheDocument();
  },
};

export const NotFound: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockRejectedValue(new Error("Traceability exception not found."));
  },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("Traceability exception not found.")).toBeInTheDocument();
  },
};


/** An approver promotes a request through the approval dialog, and rejects it only with a comment. */
export const ApprovesAndRejectsARequest: Story = {
  beforeEach: () => {
    mockApis(buildException({
      status: "under_review", covers: false, no_cover_reason: "not_approved", decided_at: null, decided_by_name: null,
      actions: ["edit", "approve", "reject", "cancel", "review"],
    }));
    spyOn(api, "post").mockResolvedValue(buildException({ actions: ["resubmit"] }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Traceability exception actions" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Reject" }));
    const reject = within(await within(document.body).findByRole("dialog", { name: "Reject this exception?" }));
    await expect(reject.getByRole("button", { name: "Reject" })).toBeDisabled();
    await userEvent.click(reject.getByRole("button", { name: /Close/ }));
    await userEvent.click(canvas.getByRole("button", { name: "Traceability exception actions" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Promote to Approved" }));
    const approve = within(await within(document.body).findByRole("dialog", { name: "Approve this exception?" }));
    await userEvent.click(approve.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${BASE}/approve`, { comment: "" }));
    await expect(await canvas.findByText("Covering", { selector: ".badge" })).toBeInTheDocument();
  },
};
