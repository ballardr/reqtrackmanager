import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../api/client";
import type { ArtefactLinkCandidate, ArtefactLinkTypeOption, LinkGraph } from "../api/artefactLinks";
import type { ActionResult, ActionTypeDefinition, ChangeEntry, FileAsset, LinkTypeDefinition, ModuleNavEntry, OrgUser, ProjectRole, RequirementAction, RequirementVersionEntry } from "../api/types";
import {
  buildCandidate, buildGraph, buildGraphNode, buildOption,
} from "../testing/artefactLinksFixtures";
import { activityPage, buildActivityEntry } from "../testing/recordActivityFixtures";
import {
  buildActionType,
  buildComment,
  buildFileAsset,
  buildLinkType,
  projectLinkTypesPayload,
  buildProjectListItem,
  buildRequirement,
  buildRequirementAction,
  buildUser,
  withAuth,
  withRouter,
  withStatefulAuth,
  withTerminology,
  withToast,
  buildRequirementTypes,
} from "../testing/storybook-helpers";
import { currentLifecycleStep, promoteViaTrack } from "../testing/lifecycleTrack";
import { chooseRecordAction, recordActionNames } from "../testing/recordActions";
import { buildAlias, buildAliasSettings, buildAliasTree } from "../testing/requirementAliasFixtures";
import type { ApprovalStatus } from "../api/approvalSeparation";
import { RequirementDetailPage } from "./RequirementDetailPage";
import { clickThatCloses } from "../testing/clickThatCloses";

const PROJECT_ID = "project-1";
const REQUIREMENT_ID = "requirement-1";

/**
 * Routes the `api.get`/list calls of RequirementDetailPage's parallel fetches. `myRoles` drives `useMyProjectRoles`
 * (`GET /projects/{id}/my-roles`), a backend-mirroring permission derivation (docs/decisions.md); these stories pin the
 * button visibility against `rbac.py`'s role hierarchy so drift fails a story. `links`/`linkedActions` populate the
 * Links/Actions cards and default to empty.
 */
function mockRequirementDetailApis(
  myRoles: ProjectRole[],
  requirementOverrides: Parameters<typeof buildRequirement>[0] = {},
  extra: {
    // The Links panel's data (`artefactLinksApi`): the depth-1 link graph around the
    // requirement, the link types usable from it, and the records a link could point at.
    // Each defaults to "no links, nothing to link to".
    linkGraph?: LinkGraph;
    linkOptions?: ArtefactLinkTypeOption[];
    linkCandidates?: ArtefactLinkCandidate[];
    linkedActions?: (RequirementAction & { result?: ActionResult | null })[];
    projectActions?: RequirementAction[];
    history?: RequirementVersionEntry[];
    // The record's activity timeline (the aside's Activity tab).
    activity?: ChangeEntry[];
    orgResources?: FileAsset[];
    orgUsers?: OrgUser[];
    orgUserSearchMembers?: OrgUser[];
    // Modules enabled for the project (`GET /enabled-modules`); none by default.
    enabledModules?: ModuleNavEntry[];
    // The organisation's `force_require_change_request_for_approved_links`, read by a bare `GET /orgs/{id}` (any member); default false.
    orgForceLinksLocked?: boolean;
    // The project's `require_change_request_for_approved_links`/`exempt_from_org_link_lock`, from the `GET /projects/{id}` fetch; default false.
    requireCrForLinks?: boolean;
    exemptFromOrgLinkLock?: boolean;
    // What the approval policy and approval separation say to the viewer (`GET .../approval-separation/status/...`).
    approvalStatus?: ApprovalStatus;
  } = {}
) {
  const requirement = buildRequirement({ id: REQUIREMENT_ID, project_id: PROJECT_ID, ...requirementOverrides });
  const linkTypes: LinkTypeDefinition[] = [buildLinkType({ id: "lt1", forward_name: "Depends on", reverse_name: "Is a dependency of" })];
  const actionTypes: ActionTypeDefinition[] = [buildActionType({ id: "at1", name: "Review" })];
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/my-roles")) return { roles: myRoles };
    if (extra.approvalStatus && path.includes("/approval-separation/status/")) return extra.approvalStatus;
    if (path.includes("archived=false")) return [buildProjectListItem({ id: PROJECT_ID, my_roles: myRoles })];
    if (path.endsWith(`/requirements/${REQUIREMENT_ID}`)) return requirement;
    if (path.endsWith("/history")) return extra.history ?? [];
    if (path.endsWith("/comments")) return [buildComment({ author_display_name: "Jamie Lee" })];
    if (path.endsWith(`/requirements/${REQUIREMENT_ID}/files`)) return [];
    if (path.includes("custom-fields")) return [];
    if (path.endsWith("/stages")) return [];
    if (path.endsWith("/requirement-types")) return buildRequirementTypes();
    if (path.includes("/activity")) return activityPage(extra.activity ?? []);
    if (path.includes(`/artefacts/requirement/${REQUIREMENT_ID}/link-graph`)) return extra.linkGraph ?? buildGraph();
    if (path.includes(`/artefacts/requirement/${REQUIREMENT_ID}/link-types`)) return extra.linkOptions ?? [];
    if (path.includes(`/artefacts/requirement/${REQUIREMENT_ID}/link-browse`)) return null;
    if (path.includes(`/artefacts/requirement/${REQUIREMENT_ID}/link-candidates`)) {
      return { items: extra.linkCandidates ?? [], truncated: false };
    }
    if (path.endsWith("/link-candidate-projects")) return { items: [], truncated: false };
    if (path.endsWith("/link-types")) return projectLinkTypesPayload(linkTypes);
    if (path.endsWith(`/requirements/${REQUIREMENT_ID}/actions`)) return extra.linkedActions ?? [];
    if (path.endsWith("/action-types")) return actionTypes;
    if (path.endsWith(`/projects/${PROJECT_ID}/actions`)) return extra.projectActions ?? [];
    if (path.endsWith(`/projects/${PROJECT_ID}`)) {
      return {
        organization_id: "org-1",
        require_change_request_for_approved_links: extra.requireCrForLinks ?? false,
        exempt_from_org_link_lock: extra.exemptFromOrgLinkLock ?? false,
      };
    }
    // Checked before the "/link-types"/"/users" branches below, which this
    // bare org-detail path doesn't match (no further segment).
    if (path.endsWith("/orgs/org-1")) {
      return { force_require_change_request_for_approved_links: extra.orgForceLinksLocked ?? false };
    }
    if (path.endsWith("/requirement-aliases")) return buildAliasSettings();
    if (path.endsWith("/components")) return buildAliasTree().components;
    if (path.endsWith("/categories")) return buildAliasTree().categories;
    if (path.endsWith("/enabled-modules")) return extra.enabledModules ?? [];
    if (path.endsWith("/resources")) return extra.orgResources ?? [];
    if (path.includes("/users/search")) {
      const needle = new URLSearchParams(path.split("?")[1]).get("q")?.toLowerCase() ?? "";
      const pool = extra.orgUserSearchMembers ?? extra.orgUsers ?? [];
      return { members: pool.filter((u) => u.display_name.toLowerCase().includes(needle)), external: null };
    }
    if (path.includes("/users")) return extra.orgUsers ?? [];
    throw new Error(`unmocked path: ${path}`);
  });
  spyOn(api, "post").mockResolvedValue(buildComment({ author_display_name: "Alex Morgan" }));
  return requirement;
}

const meta: Meta<typeof RequirementDetailPage> = {
  title: "Pages/RequirementDetailPage",
  component: RequirementDetailPage,
  decorators: [
    withAuth(buildUser({ id: "user-1", display_name: "Alex Morgan" })),
    withRouter(
      `/projects/${PROJECT_ID}/requirements/${REQUIREMENT_ID}`,
      "/projects/:projectId/requirements/:requirementId"
    ),
    withToast(),
  ],
};
export default meta;

type Story = StoryObj<typeof RequirementDetailPage>;

/** A plain member (no stakeholder, manager or admin role) gets the read-only view although the requirement is unlocked
 * (`canEdit = canArchive || myRoles.includes("stakeholder")` in the page). */
export const MemberSeesReadOnlyView: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["member"]);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText(/Users can reset a forgotten password/)).toBeInTheDocument());
    await expect(canvas.queryByLabelText("Name")).not.toBeInTheDocument();
    await expect(await recordActionNames(canvas, "Requirement")).not.toContain("Archive");
    await expect(canvas.getByRole("link", { name: "← Requirements" })).toHaveAttribute("href", `/projects/${PROJECT_ID}/requirements`);
  },
};

/** A requirement that sits in further components lists each place with its code, and a manager can act on a further place. */
export const ListsTheCodesOfTheComponentsARequirementSitsIn: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["project_manager"], {
      unique_code: "SW-PERF-001", component_id: "c-sw", category_id: "k-perf", aliases: [buildAlias()],
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("heading", { name: "Components and codes" })).toBeInTheDocument();
    await expect(await canvas.findByLabelText("Code HW-COOL-002")).toBeInTheDocument();
    await expect(canvas.getByLabelText("Code SW-PERF-001")).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Actions for HW-COOL-002" })).toBeInTheDocument();
  },
};

/** Components and codes sits below the requirement's own details and above the discussion, which is last. */
export const ComponentsAndCodesSitsBelowTheDetailsAndAboveTheComments: Story = {
  beforeEach: ListsTheCodesOfTheComponentsARequirementSitsIn.beforeEach,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("heading", { name: "Components and codes" });
    const headings = canvas.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    await expect(headings.indexOf("Details")).toBeLessThan(headings.indexOf("Components and codes"));
    await expect(headings.indexOf("Components and codes")).toBeLessThan(headings.indexOf("Versions"));
    await expect(headings[headings.length - 1]).toBe("Comments");
  },
};

/** A record that cannot be loaded says so, instead of leaving the spinner up. */
export const UnavailableRequirementShowsNotFound: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockRejectedValue(new Error("Not found"));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Not found")).toBeInTheDocument());
  },
};

/** A stakeholder can edit the form fields while the requirement is an unlocked draft but cannot archive or complete (`canArchive` stays false). */
export const StakeholderCanEditNotArchive: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["stakeholder"], { status: "draft" });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByLabelText("Name")).toBeInTheDocument());
    await expect(await recordActionNames(canvas, "Requirement")).not.toContain("Archive");
    await expect(canvas.queryByRole("button", { name: "Next step: Completed" })).not.toBeInTheDocument();
  },
};

/** A draft requirement shows a project manager "Promote to Approved" (`requires_approval` is true for draft/reviewed) but not "Make change
 * request" (a change request targets only a locked requirement); a stakeholder sees neither, since approval is manager-only. */
export const ManagerCanApproveDraftRequirement: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["project_manager"], { status: "draft" });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("button", { name: "Next step: Approved" });
    await expect(await recordActionNames(canvas, "Requirement")).not.toContain("Make change request");

    await promoteViaTrack(canvas, "Approved");
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Approve this requirement?" }));
    await userEvent.type(dialog.getByLabelText("Approval comment"), "Checked against the interface spec");
    await userEvent.click(dialog.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(within(document.body).getByText("Requirement approved")).toBeInTheDocument());
    await expect(api.post).toHaveBeenCalledWith(
      `/api/v1/projects/${PROJECT_ID}/requirements/${REQUIREMENT_ID}/approve`,
      { comment: "Checked against the interface spec" },
    );
  },
};

/** The track is Draft, Approved, Completed: no product action sets Reviewed, so that step appears only while a requirement holds the status. */
export const TrackShowsReviewedOnlyForAReviewedRequirement: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["project_manager"], { status: "draft" });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("button", { name: "Next step: Approved" });
    await expect(within(canvasElement.querySelector<HTMLElement>(".lifecycle-track__steps")!).queryByText("Reviewed")).not.toBeInTheDocument();
  },
};

/** A requirement that already holds Reviewed shows that step, current, and can still be promoted to Approved. */
export const ReviewedRequirementShowsItsStep: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["project_manager"], { status: "reviewed" });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("button", { name: "Next step: Approved" });
    await expect(currentLifecycleStep(canvasElement)).toBe("Reviewed");
  },
};

/** The approval comment is optional: confirming with the box empty sends no comment. */
export const ManagerApprovesWithoutAComment: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["project_manager"], { status: "draft" });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await promoteViaTrack(canvas, "Approved");
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Approve this requirement?" }));
    await expect(dialog.getByLabelText("Approval comment")).not.toBeRequired();
    await userEvent.click(dialog.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(within(document.body).getByText("Requirement approved")).toBeInTheDocument());
    await expect(api.post).toHaveBeenCalledWith(
      `/api/v1/projects/${PROJECT_ID}/requirements/${REQUIREMENT_ID}/approve`,
      { comment: null },
    );
  },
};

/** Cancelling the approve dialog approves nothing. */
export const ManagerCancelsApprove: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["project_manager"], { status: "draft" });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await promoteViaTrack(canvas, "Approved");
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Approve this requirement?" }));
    await userEvent.click(dialog.getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(within(document.body).queryByRole("dialog")).not.toBeInTheDocument());
    await expect(api.post).not.toHaveBeenCalledWith(expect.stringContaining("/approve"), expect.anything());
  },
};

export const StakeholderDoesNotSeeApproveOnDraftRequirement: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["stakeholder"], { status: "draft" });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByLabelText("Name")).toBeInTheDocument());
    await expect(canvas.queryByRole("button", { name: "Next step: Approved" })).not.toBeInTheDocument();
    await expect(await recordActionNames(canvas, "Requirement")).not.toContain("Make change request");
  },
};

const RESTRICTED: ApprovalStatus = {
  self_approved: false, approved_by_name: null, approved_at: null, needs_other_approver: false, restricted: true,
  policy_approver: false, restriction: "The approval policy allows only these to approve: Safety board.",
};

/** Where only named approvers may approve, a project manager who is not one sees why and is offered no approval. */
export const ManagerSeesWhyApprovalIsRestricted: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["project_manager"], { status: "draft" }, { approvalStatus: RESTRICTED });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("img", { name: /allows only these to approve: Safety board/ })).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Next step: Approved" })).not.toBeInTheDocument();
  },
};

/** A person the policy names is offered approval, whatever their project role. */
export const NamedApproverIsOfferedApproval: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["stakeholder"], { status: "draft" }, {
      approvalStatus: { ...RESTRICTED, policy_approver: true, restriction: null },
    });
  },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByRole("button", { name: "Next step: Approved" })).toBeInTheDocument();
  },
};

/** A project manager can archive and, because status is "approved", mark the requirement completed. Approved is locked for
 * every role (C-G-12), so "Make change request" is offered instead of an edit form, and "Approve" is not. */
export const ManagerCanArchiveAndComplete: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["project_manager"], { status: "approved" });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("button", { name: "Requirement actions" })).toBeInTheDocument());
    await expect(await recordActionNames(canvas, "Requirement")).toContain("Archive");
    await expect(canvas.getByRole("button", { name: "Next step: Completed" })).toBeInTheDocument();
    await expect(await recordActionNames(canvas, "Requirement")).toContain("Make change request");
    await expect(canvas.queryByRole("button", { name: "Next step: Approved" })).not.toBeInTheDocument();
  },
};

/** Archiving opens the shared `ConfirmDialog`, then shows a success toast (Principle 7) before navigating back to the list. */
export const ArchivingConfirmsAndShowsToast: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["project_manager"], { status: "approved" });
    spyOn(api, "delete").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("button", { name: "Requirement actions" })).toBeInTheDocument());
    await chooseRecordAction(canvas, "Requirement", "Archive");

    const dialog = within(document.body).getByRole("dialog", { name: "Archive this requirement?" });
    clickThatCloses(within(dialog).getByRole("button", { name: "Archive" }));

    await waitFor(() =>
      expect(api.delete).toHaveBeenCalledWith(`/api/v1/projects/${PROJECT_ID}/requirements/${REQUIREMENT_ID}`)
    );
    await expect(within(document.body).getByText("Requirement archived")).toBeInTheDocument();
  },
};

/** Cancelling the dialog leaves the requirement untouched: no delete call, no toast. */
export const ArchivingCanBeCancelled: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["project_manager"], { status: "approved" });
    spyOn(api, "delete").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("button", { name: "Requirement actions" })).toBeInTheDocument());
    await chooseRecordAction(canvas, "Requirement", "Archive");

    const dialog = within(document.body).getByRole("dialog", { name: "Archive this requirement?" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));

    await expect(within(document.body).queryByRole("dialog")).not.toBeInTheDocument();
    await expect(api.delete).not.toHaveBeenCalled();
  },
};

/** An archived requirement shows "Restore" instead of "Archive" and an "Archived" badge; Restore calls `/unarchive` directly with
 * no `ConfirmDialog` (as `ProjectAdminPage.tsx`'s unarchive button) and shows a success toast. */
export const ArchivedRequirementShowsRestoreButton: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["project_manager"], { is_archived: true });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("button", { name: "Requirement actions" })).toBeInTheDocument());
    await expect(await recordActionNames(canvas, "Requirement")).toEqual(expect.arrayContaining(["Restore"]));
    await expect(await recordActionNames(canvas, "Requirement")).not.toContain("Archive");
    await expect(canvas.getByText("Archived", { selector: ".badge" })).toBeInTheDocument();

    await chooseRecordAction(canvas, "Requirement", "Restore");
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(`/api/v1/projects/${PROJECT_ID}/requirements/${REQUIREMENT_ID}/unarchive`)
    );
    await expect(within(document.body).getByText("Requirement restored")).toBeInTheDocument();
  },
};

/** Once completed (C-G-11: `is_completed` overlays `approved`), a manager sees "Revert completion" in the actions menu instead of the next step and a
 * "Completed" step current in the lifecycle track. */
export const CompletedRequirementShowsRevert: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["project_administrator"], {
      status: "approved", is_completed: true, completed_at: "2026-02-01T09:00:00Z", completed_by: "user-1",
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(currentLifecycleStep(canvasElement)).toBe("Completed"));
    await expect(await recordActionNames(canvas, "Requirement")).toContain("Revert completion");
    await expect(canvas.queryByRole("button", { name: "Next step: Completed" })).not.toBeInTheDocument();
    await expect(canvas.getByText("Status: Approved")).toBeInTheDocument();
  },
};

/** A locked requirement is read-only for every role, including a manager; editing resumes only through an approved change request. */
export const LockedRequirementIsReadOnlyForManager: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["project_manager"], { is_locked: true, status: "approved" });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    // The padlock on the current step names the reason.
    await waitFor(() => expect(canvas.getAllByRole("img", { name: /^Locked: use a change request to modify/ }).length).toBeGreaterThan(0));
    await expect(canvas.queryByLabelText("Name")).not.toBeInTheDocument();
    // Archive is still available to a manager even while locked.
    await expect(await recordActionNames(canvas, "Requirement")).toContain("Archive");
  },
};

export const ReviewSectionRecordOutcome: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["project_manager"], { review_date: "2026-03-01", reviewer: null });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Record review outcome")).toBeInTheDocument());
    await userEvent.selectOptions(canvas.getByLabelText("Record review outcome"), "failed");
    await expect(canvas.getByLabelText("Comment")).toBeInTheDocument();
  },
};

export const PostComment: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["stakeholder"]);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText(/Jamie Lee/)).toBeInTheDocument());
    await userEvent.type(canvas.getByLabelText("Add a comment"), "Looks correct to me.");
    await userEvent.click(canvas.getByRole("button", { name: "Add comment" }));
    await waitFor(() => expect(api.post).toHaveBeenCalled());
  },
};

const OTHER_REQUIREMENT = buildGraphNode({
  type: "requirement", id: "requirement-2", type_label: "Requirement",
  label: "AUTH-LOG-002 Users can enable two-factor authentication", status: "approved",
});
const DEPENDS_ON: ArtefactLinkTypeOption = buildOption({
  link_type_id: "lt1", forward_name: "Depends on", reverse_name: "Is a dependency of", phrase: "Depends on",
  other_types: [{ type: "requirement", label: "Requirement", can_create: false }],
});
const OTHER_REQUIREMENT_CANDIDATE = buildCandidate({
  type: "requirement", id: "requirement-2", type_label: "Requirement", label: OTHER_REQUIREMENT.label,
});

/** The Links panel (the aside's shared `ArtefactLinksPanel`) lists the requirement's links as the
 * server resolved them — phrase, linked record, label-mapped status — with no client-side
 * direction logic. */
export const LinksPanelPopulated: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["stakeholder"], {}, {
      linkGraph: buildGraph([[OTHER_REQUIREMENT, { id: "link1", phrase: "Depends on", flow: "upstream", outgoing: true }]]),
    });
    return showRelationshipLabels();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("link", { name: /AUTH-LOG-002/ })).toBeInTheDocument());
    await expect(canvas.getByText("Depends on", { selector: ".artefact-links__phrase-label" })).toBeInTheDocument();
    await expect(canvas.getByText("Approved", { selector: ".artefact-links__meta" })).toBeInTheDocument();
  },
};

/** The Links panel hides relationship labels by default; these stories read them, so turn them on (and back off after). */
function showRelationshipLabels(): () => void {
  localStorage.setItem("reqtrack.links.showRelationships", "1");
  return () => localStorage.removeItem("reqtrack.links.showRelationships");
}

/** A requirement's link to a Compliance standard's clause is an ordinary link: the shared panel lists it
 * under the clause's type, labelled with the standard, version and clause, and this page needs no
 * Compliance-specific section. */
export const LinksPanelShowsAComplianceClauseLink: Story = {
  beforeEach: () => {
    const restore = showRelationshipLabels();
    mockRequirementDetailApis(["stakeholder"], {}, {
      linkGraph: buildGraph([[
        buildGraphNode({
          type: "compliance_requirement", id: "clause-1", type_label: "Compliance standard clause",
          label: "ISO-27001 v2.0 · A.5.15 Logical access control", status: "published", project_id: null,
        }),
        { id: "clause-link", phrase: "Derives from", flow: "upstream", outgoing: true },
      ]]),
    });
    return restore;
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("heading", { name: "Compliance standard clause" })).toBeInTheDocument());
    await expect(canvas.getByText("ISO-27001 v2.0 · A.5.15 Logical access control")).toBeInTheDocument();
    await expect(canvas.getByText("Derives from", { selector: ".artefact-links__phrase-label" })).toBeInTheDocument();
    await expect(canvas.getByText("Published")).toBeInTheDocument();
  },
};

/** "Add link" in the panel opens the shared dialog; the requirement-to-requirement case posts to
 * the generic link endpoint with the chosen relationship's link type and orientation. */
export const AddLink: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["stakeholder"], {}, {
      linkOptions: [DEPENDS_ON],
      linkCandidates: [OTHER_REQUIREMENT_CANDIDATE],
    });
    spyOn(api, "post").mockResolvedValue({});
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Add link" }));
    const modal = within(document.body).getByRole("dialog", { name: "Add a link" });
    // One record type is offered, so it is preselected and its records are listed; the relationship
    // is chosen after the record and preselected when only one is usable.
    await within(modal).findByRole("option", { name: /AUTH-LOG-002/ });
    await userEvent.selectOptions(within(modal).getByLabelText("Record"), "requirement-2");
    await waitFor(() => expect(within(modal).getByLabelText("Relationship")).toHaveValue("lt1:outgoing"));
    await userEvent.click(within(modal).getByRole("button", { name: "Add link" }));
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        `/api/v1/projects/${PROJECT_ID}/artefacts/requirement/${REQUIREMENT_ID}/links`,
        { link_type_id: "lt1", direction: "outgoing", other_type: "requirement", other_id: "requirement-2", other_project_id: undefined }
      )
    );
    await waitFor(() => expect(within(document.body).queryByRole("dialog", { name: "Add a link" })).not.toBeInTheDocument());
  },
};

/** Removing a link opens the shared `ConfirmDialog` (Tier 1) instead of firing `DELETE` immediately. */
export const ConfirmsACarriedOverActionLink: Story = {
  beforeEach: () => {
    const carried = { ...buildRequirementAction({ title: "Bench test the bus" }), link_id: "link-9", link_note: "Copied from REQ-001" };
    mockRequirementDetailApis(["project_manager"], {}, { linkedActions: [carried] });
    spyOn(api, "post").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Copied from REQ-001")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "Actions for Bench test the bus" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Confirm link" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      `/api/v1/projects/${PROJECT_ID}/artefacts/requirement/${REQUIREMENT_ID}/links/link-9/confirm`,
    ));
  },
};

export const RemoveLinkConfirms: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["stakeholder"], {}, {
      linkGraph: buildGraph([[OTHER_REQUIREMENT, { id: "link1", phrase: "Depends on", outgoing: true }]]),
    });
    spyOn(api, "delete").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: /Remove link: Depends on AUTH-LOG-002/ }));

    const dialog = within(document.body).getByRole("dialog", { name: "Remove this link?" });
    await expect(dialog).toBeVisible();
    await expect(api.delete).not.toHaveBeenCalled();

    await userEvent.click(within(dialog).getByRole("button", { name: "Remove link" }));
    await waitFor(() =>
      expect(api.delete).toHaveBeenCalledWith(`/api/v1/projects/${PROJECT_ID}/artefacts/requirement/${REQUIREMENT_ID}/links/link1`)
    );
  },
};

/** When the project opts into `require_change_request_for_approved_links` (or an organisation-wide force applies, minus exemption)
 * and the requirement is locked, adding a link needs a reason and submits an `ADD_LINK` change request instead of the direct endpoint. */
export const AddLinkRoutesThroughChangeRequestOnceLinksLocked: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["stakeholder"], { is_locked: true, status: "approved" }, {
      linkOptions: [DEPENDS_ON],
      linkCandidates: [OTHER_REQUIREMENT_CANDIDATE],
      requireCrForLinks: true,
    });
    spyOn(api, "post").mockResolvedValue({});
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Add link" }));
    const modal = within(document.body).getByRole("dialog", { name: "Add a link" });
    await within(modal).findByRole("option", { name: /AUTH-LOG-002/ });
    await userEvent.selectOptions(within(modal).getByLabelText("Record"), "requirement-2");
    const proposeButton = within(modal).getByRole("button", { name: "Propose link" });
    await expect(proposeButton).toBeDisabled();
    await userEvent.type(within(modal).getByLabelText("Reason for change"), "traceability gap found during review");
    await userEvent.click(proposeButton);

    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        `/api/v1/projects/${PROJECT_ID}/change-requests`,
        expect.objectContaining({
          kind: "add_link", requirement_id: REQUIREMENT_ID,
          proposed_links: [expect.objectContaining({
            link_type_id: "lt1", direction: "outgoing", other_type: "requirement", other_id: "requirement-2",
          })],
          reason: "traceability gap found during review",
        })
      )
    );
    expect(api.post).not.toHaveBeenCalledWith(
      `/api/v1/projects/${PROJECT_ID}/artefacts/requirement/${REQUIREMENT_ID}/links`, expect.anything()
    );
    await waitFor(() => expect(within(document.body).getByText("Change request created")).toBeInTheDocument());
  },
};

/** Same `requireCrForLinks && is_locked` gate as `AddLinkRoutesThroughChangeRequestOnceLinksLocked`
 * above, for removing an existing link. */
export const RemoveLinkRoutesThroughChangeRequestOnceLinksLocked: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["stakeholder"], { is_locked: true, status: "approved" }, {
      linkGraph: buildGraph([[OTHER_REQUIREMENT, { id: "link1", phrase: "Depends on", outgoing: true }]]),
      requireCrForLinks: true,
    });
    spyOn(api, "post").mockResolvedValue({});
    spyOn(api, "delete").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: /Remove link: Depends on AUTH-LOG-002/ }));

    const dialog = within(document.body).getByRole("dialog", { name: "Remove this link?" });
    const confirmButton = within(dialog).getByRole("button", { name: "Request removal" });
    await expect(confirmButton).toBeDisabled();
    await userEvent.type(within(dialog).getByLabelText("Reason for change"), "link was created in error");
    await expect(confirmButton).toBeEnabled();
    await userEvent.click(confirmButton);

    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        `/api/v1/projects/${PROJECT_ID}/change-requests`,
        expect.objectContaining({ kind: "remove_link", requirement_id: REQUIREMENT_ID, proposed_link_id: "link1", reason: "link was created in error" })
      )
    );
    expect(api.delete).not.toHaveBeenCalled();
  },
};

/** The Actions card shows a linked action with its outcome badge and a link to `ActionDetailPage`. */
export const ActionsCardPopulated: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["stakeholder"], {}, {
      linkedActions: [{ ...buildRequirementAction({ id: "action-1", unique_code: "ACT-001", title: "Review password reset flow" }), result: { requirement_id: "req-1", result: "passed" as const, note: null, recorded_by: "user-1", recorded_at: "2026-02-01T09:00:00Z" } }],
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText(/ACT-001/)).toBeInTheDocument());
    await expect(canvas.getByText("Passed", { selector: ".badge" })).toBeInTheDocument();
  },
};

/** "Link existing action" opens a `Popover` (one field, the style guide's Popover case, not `SidePanel`). */
export const LinkExistingAction: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["stakeholder"], {}, {
      projectActions: [buildRequirementAction({ id: "action-9", unique_code: "ACT-009", title: "Existing action to attach" })],
    });
    spyOn(api, "post").mockResolvedValue(buildComment());
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("button", { name: "Link existing action" })).toBeInTheDocument());
    await expect(canvas.queryByLabelText("Link existing action")).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Link existing action" }));

    const popover = within(document.body).getByRole("dialog", { name: "Link existing action" });
    await userEvent.selectOptions(within(popover).getByLabelText("Link existing action"), "action-9");
    await userEvent.click(within(popover).getByRole("button", { name: "Link existing action" }));
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        `/api/v1/projects/${PROJECT_ID}/requirements/${REQUIREMENT_ID}/actions`,
        { action_id: "action-9" }
      )
    );
  },
};

/** Same lock rule as `CreateAndLinkActionRoutesThroughChangeRequestOnceLocked`,
 * above, for the link-existing side of the split. */
export const LinkExistingActionRoutesThroughChangeRequestOnceLocked: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["project_manager"], { is_locked: true, status: "approved" }, {
      projectActions: [buildRequirementAction({ id: "action-9", unique_code: "ACT-009", title: "Existing action to attach" })],
    });
    spyOn(api, "post").mockResolvedValue({});
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Link existing action" }));

    const popover = within(document.body).getByRole("dialog", { name: "Link existing action" });
    await userEvent.selectOptions(within(popover).getByLabelText("Link existing action"), "action-9");
    const linkButton = within(popover).getByRole("button", { name: "Link existing action" });
    await expect(linkButton).toBeDisabled();
    await userEvent.type(within(popover).getByLabelText("Reason for change"), "this review already covers it");
    await userEvent.click(linkButton);

    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        `/api/v1/projects/${PROJECT_ID}/change-requests`,
        expect.objectContaining({
          kind: "add_action", requirement_id: REQUIREMENT_ID,
          proposed_action_link_id: "action-9", reason: "this review already covers it",
        })
      )
    );
    expect(api.post).not.toHaveBeenCalledWith(
      `/api/v1/projects/${PROJECT_ID}/requirements/${REQUIREMENT_ID}/actions`, expect.anything()
    );
  },
};

/** "Create and link a new action" opens a `Modal`: a new `Action` is not contextual detail of the record (Principle 3). */
export const CreateAndLinkAction: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["stakeholder"]);
    spyOn(api, "post").mockResolvedValue(buildComment());
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("No actions linked yet.")).toBeInTheDocument());
    await expect(canvas.queryByLabelText("Title")).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Create and link a new action" }));

    const panel = within(document.body).getByRole("dialog", { name: "Create and link a new action" });
    await userEvent.type(within(panel).getByLabelText("Title"), "Verify audit log retention");
    await userEvent.selectOptions(within(panel).getByLabelText("Type"), "at1");
    await userEvent.click(within(panel).getByRole("button", { name: "Create" }));
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        `/api/v1/projects/${PROJECT_ID}/requirements/${REQUIREMENT_ID}/actions/create-and-link`,
        expect.objectContaining({ title: "Verify audit log retention", action_type_id: "at1" })
      )
    );
    // A successful create closes the panel.
    await waitFor(() => expect(within(document.body).queryByRole("dialog", { name: "Create and link a new action" })).not.toBeInTheDocument());
  },
};

/** Once the requirement is locked (APPROVED/COMPLETED), "Create and link a new action" requires a reason and submits an
 * `ADD_ACTION` change request instead of calling the direct create-and-link endpoint, as the requirement's own fields do. */
export const CreateAndLinkActionRoutesThroughChangeRequestOnceLocked: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["project_manager"], { is_locked: true, status: "approved" });
    spyOn(api, "post").mockResolvedValue({});
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("No actions linked yet.")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "Create and link a new action" }));

    const panel = within(document.body).getByRole("dialog", { name: "Create and link a new action" });
    await userEvent.type(within(panel).getByLabelText("Title"), "Verify audit log retention");
    await userEvent.selectOptions(within(panel).getByLabelText("Type"), "at1");
    const createButton = within(panel).getByRole("button", { name: "Create" });
    await expect(createButton).toBeDisabled();
    await userEvent.type(within(panel).getByLabelText("Reason for change"), "found a gap during final review");
    await expect(createButton).toBeEnabled();
    await userEvent.click(createButton);

    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        `/api/v1/projects/${PROJECT_ID}/change-requests`,
        expect.objectContaining({
          kind: "add_action", requirement_id: REQUIREMENT_ID,
          proposed_action_title: "Verify audit log retention", proposed_action_type_id: "at1",
          reason: "found a gap during final review",
        })
      )
    );
    expect(api.post).not.toHaveBeenCalledWith(
      expect.stringContaining("/actions/create-and-link"), expect.anything()
    );
    await waitFor(() => expect(within(document.body).getByText("Change request created")).toBeInTheDocument());
  },
};

/** Unlinking an action opens the shared `ConfirmDialog` (Tier 1) instead of firing `DELETE` immediately. */
export const UnlinkActionConfirms: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["stakeholder"], {}, {
      linkedActions: [{ ...buildRequirementAction({ id: "action-1", unique_code: "ACT-001", title: "Review password reset flow" }), result: { requirement_id: "req-1", result: "passed" as const, note: null, recorded_by: "user-1", recorded_at: "2026-02-01T09:00:00Z" } }],
    });
    spyOn(api, "delete").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText(/ACT-001/)).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "Unlink" }));

    const dialog = within(document.body).getByRole("dialog", { name: "Unlink this action?" });
    await expect(dialog).toBeVisible();
    await expect(api.delete).not.toHaveBeenCalled();

    await userEvent.click(within(dialog).getByRole("button", { name: "Unlink" }));
    await waitFor(() =>
      expect(api.delete).toHaveBeenCalledWith(`/api/v1/projects/${PROJECT_ID}/requirements/${REQUIREMENT_ID}/actions/action-1`)
    );
  },
};

/** Once the requirement is locked, unlinking an action requires a reason and submits a `REMOVE_ACTION` change request instead of
 * calling `DELETE`; this holds across every project, unlike the link stories above, which also need the project's opt-in. */
export const UnlinkActionRoutesThroughChangeRequestOnceLocked: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["stakeholder"], { is_locked: true, status: "approved" }, {
      linkedActions: [{ ...buildRequirementAction({ id: "action-1", unique_code: "ACT-001", title: "Review password reset flow" }), result: { requirement_id: "req-1", result: "passed" as const, note: null, recorded_by: "user-1", recorded_at: "2026-02-01T09:00:00Z" } }],
    });
    spyOn(api, "post").mockResolvedValue({});
    spyOn(api, "delete").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText(/ACT-001/)).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "Unlink" }));

    const dialog = within(document.body).getByRole("dialog", { name: "Unlink this action via change request?" });
    const confirmButton = within(dialog).getByRole("button", { name: "Unlink" });
    await expect(confirmButton).toBeDisabled();
    await userEvent.type(within(dialog).getByLabelText("Reason for change"), "superseded by a new review");
    await expect(confirmButton).toBeEnabled();
    await userEvent.click(confirmButton);

    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        `/api/v1/projects/${PROJECT_ID}/change-requests`,
        expect.objectContaining({ kind: "remove_action", requirement_id: REQUIREMENT_ID, proposed_action_link_id: "action-1", reason: "superseded by a new review" })
      )
    );
    expect(api.delete).not.toHaveBeenCalled();
  },
};

/**
 * C-C-03: "Make change request", the archive confirm dialog and every other `strings.requirements.*` string read the
 * project's Terminology (the `{requirement}`/`{changeRequest}` tokens) through `useStrings()`, so an override reaches this page.
 */
export const TerminologyOverrideAppliesThroughoutPage: Story = {
  decorators: [withTerminology({ requirement: "Spec", change_request: "ECR" })],
  beforeEach: () => {
    mockRequirementDetailApis(["project_manager"], { status: "approved" });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("button", { name: "Spec actions" })).toBeInTheDocument());
    // The "Make a change request" menu item picks up the {changeRequest} token.
    await expect(await recordActionNames(canvas, "Spec")).toContain("Make ECR");

    // The archive confirm dialog's title picks up the {requirement} token.
    await chooseRecordAction(canvas, "Spec", "Archive");
    await expect(within(document.body).getByRole("dialog", { name: "Archive this Spec?" })).toBeInTheDocument();
  },
};

/** The versions table renders each row's status through `REQUIREMENT_STATUS_LABEL`, as the status badge above it, not the raw enum. */
export const VersionHistoryShowsLabelledStatus: Story = {
  // The meta's default `withAuth` has a no-op `setUiPreference`; `withStatefulAuth` lets the view toggle take effect.
  decorators: [withStatefulAuth(buildUser({ id: "user-1", display_name: "Alex Morgan" }))],
  beforeEach: () => {
    mockRequirementDetailApis(["project_manager"], { status: "approved" }, {
      history: [
        {
          version_number: 1, name: "Reset password", reasoning: "r", clarification: "", description: "",
          status: "reviewed", owner: { type: "user", id: "user-1", label: "Alex Morgan", member_count: null, exists: true }, target_stage_id: "s1", level: "requirement", type_name: null,
          change_note: "Initial submission", change_request_id: null, created_by: "user-1",
          created_at: "2026-01-01T00:00:00Z", valid_to: "2026-01-02T00:00:00Z",
        },
      ],
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Initial submission")).toBeInTheDocument());
    await expect(canvas.getByRole("cell", { name: "Reviewed" })).toBeInTheDocument();
    await expect(canvas.queryByRole("cell", { name: "reviewed" })).not.toBeInTheDocument();
  },
};

/** The version ledger is a body section ("Versions"); what happened to the record is the aside's
 * Activity tab. Uses `withStatefulAuth` so the tab choice (a per-viewer preference) takes effect. */
export const VersionsInTheBodyActivityInTheAsideTab: Story = {
  decorators: [withStatefulAuth(buildUser({ id: "user-1", display_name: "Alex Morgan" }))],
  beforeEach: () => {
    mockRequirementDetailApis(["project_manager"], {}, {
      history: [
        {
          version_number: 1, name: "Reset password", reasoning: "r", clarification: "", description: "",
          status: "reviewed", owner: { type: "user", id: "user-1", label: "Alex Morgan", member_count: null, exists: true }, target_stage_id: "s1", level: "requirement", type_name: null,
          change_note: "Initial submission", change_request_id: null, created_by: "user-1",
          created_at: "2026-01-01T00:00:00Z", valid_to: "2026-01-02T00:00:00Z",
        },
      ],
      activity: [buildActivityEntry({ action: "approved", detail: { change_note: "Approved directly." } })],
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("heading", { name: "Versions", level: 2 })).toBeInTheDocument());
    await expect(canvas.getByText("Initial submission")).toBeInTheDocument();
    // Links is the default aside tab; the timeline is one click away and not shown yet.
    await expect(canvas.getByRole("tab", { name: "Links" })).toHaveAttribute("aria-selected", "true");
    await expect(canvas.queryByText(/Alex Morgan approved/)).not.toBeInTheDocument();

    await userEvent.click(canvas.getByRole("tab", { name: "Activity" }));
    await waitFor(() => expect(canvas.getByText("Alex Morgan approved")).toBeInTheDocument());
    await expect(canvas.getByRole("tab", { name: "Activity" })).toHaveAttribute("aria-selected", "true");

    // Switching back keeps the Links panel as it was.
    await userEvent.click(canvas.getByRole("tab", { name: "Links" }));
    await expect(canvas.queryByText(/Alex Morgan approved/)).not.toBeInTheDocument();
  },
};

/** `Pattern: resource picker dialog`: "Link from shared resources" on the Attachments card opens `ResourcePickerModal` over the
 * organisation's shared resources, and "Attach selected" calls `POST .../files/link` once per selected file. */
export const LinkFromSharedResourcesAttachesFile: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["project_manager"], {}, {
      orgResources: [buildFileAsset({ id: "res-1", filename: "safety-spec.pdf", is_org_resource: true })],
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("heading", { name: "Attachments" })).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "Link from shared resources" }));

    const dialog = within(document.body).getByRole("dialog", { name: "Link from shared resources" });
    await waitFor(() => expect(within(dialog).getByText("safety-spec.pdf")).toBeInTheDocument());
    await userEvent.click(within(dialog).getByRole("checkbox"));
    await userEvent.click(within(dialog).getByRole("button", { name: "Attach 1 selected" }));

    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        `/api/v1/projects/${PROJECT_ID}/requirements/${REQUIREMENT_ID}/files/link`,
        { file_id: "res-1" }
      )
    );
    // Dialog closes once the attach succeeds.
    await waitFor(() => expect(within(document.body).queryByRole("dialog")).not.toBeInTheDocument());
  },
};

/** The button is hidden once the requirement is locked, like the direct-upload trigger in `FileAttachmentList`; attachments of a locked requirement change only via a change request. */
export const LinkFromSharedResourcesHiddenWhenLocked: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["project_manager"], { is_locked: true, status: "approved" }, {
      orgResources: [buildFileAsset({ id: "res-1", filename: "safety-spec.pdf", is_org_resource: true })],
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("heading", { name: "Attachments" })).toBeInTheDocument());
    await expect(canvas.queryByRole("button", { name: "Link from shared resources" })).not.toBeInTheDocument();
  },
};

const ORG_USERS_FOR_ASSIGNEE: OrgUser[] = [
  {
    user_id: "u1", email: "alex.morgan@example.com", display_name: "Alex Morgan", is_active: true,
    is_archived: false, roles: ["member"], display_name_locked: false, last_login_at: null, is_2fa_enabled: false, module_roles: [], custom_roles: [],
  },
  {
    user_id: "u2", email: "jamie.lee@example.com", display_name: "Jamie Lee", is_active: true,
    is_archived: false, roles: ["project_creator"], display_name_locked: false, last_login_at: null, is_2fa_enabled: false, module_roles: [], custom_roles: [],
  },
];

/** The assignee field of "Create and link a new action" is `AssigneePicker` (a searchable `UserAutocomplete`): searching narrows
 * the organisation's users and the pick is sent in the create-and-link payload. */
export const CreateActionAssigneeSearchAndAssign: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["project_manager"], {}, { orgUsers: ORG_USERS_FOR_ASSIGNEE });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Create and link a new action" }));
    const dialog = within(document.body).getByRole("dialog", { name: "Create and link a new action" });
    const panel = within(dialog);
    await userEvent.type(panel.getByLabelText("Title"), "Confirm access review");
    await userEvent.selectOptions(panel.getByLabelText("Type"), "Review");
    await userEvent.type(panel.getByRole("combobox", { name: "Assignee" }), "jamie");
    await waitFor(() => expect(panel.getByText("Jamie Lee")).toBeInTheDocument());
    await userEvent.click(panel.getByText("Jamie Lee"));
    await userEvent.click(panel.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      `/api/v1/projects/${PROJECT_ID}/requirements/${REQUIREMENT_ID}/actions/create-and-link`,
      { title: "Confirm access review", description: "", action_type_id: "at1", assignee: { type: "user", id: "u2" }, due_date: null }
    ));
  },
};

/** Picking an assignee then unassigning clears the field to its default. */
export const CreateActionAssigneeUnassign: Story = {
  beforeEach: () => {
    mockRequirementDetailApis(["project_manager"], {}, { orgUsers: ORG_USERS_FOR_ASSIGNEE });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Create and link a new action" }));
    const dialog = within(document.body).getByRole("dialog", { name: "Create and link a new action" });
    const panel = within(dialog);
    await userEvent.type(panel.getByRole("combobox", { name: "Assignee" }), "jamie");
    await userEvent.click(await panel.findByText("Jamie Lee"));
    await expect(panel.getByText("Jamie Lee (jamie.lee@example.com)")).toBeInTheDocument();
    await userEvent.click(panel.getByRole("button", { name: "Clear: Assignee" }));
    await expect(panel.getByText("Unassigned")).toBeInTheDocument();
  },
};

export const LightTheme: Story = { ...ManagerCanArchiveAndComplete, globals: { theme: "light" } };
export const DarkTheme: Story = { ...ManagerCanArchiveAndComplete, globals: { theme: "dark" } };
