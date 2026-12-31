import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../api/client";
import type {
  ChangeRequestTask, ChangeRequestVoteTally, ProjectRole, ProposedLinkPreview, Requirement, RequirementAction,
  RequirementLink,
} from "../api/types";
import { buildGraph, buildGraphNode } from "../testing/artefactLinksFixtures";
import { promoteViaTrack } from "../testing/lifecycleTrack";
import { chooseRecordAction, recordActionNames } from "../testing/recordActions";
import { activityPage } from "../testing/recordActivityFixtures";
import {
  buildActionType,
  buildChangeRequest,
  buildEndState,
  buildProposedLink,
  buildProjectListItem,
  buildRequirement,
  buildRequirementAction,
  buildUser,
  withAuth,
  withRouter,
  withToast,
} from "../testing/storybook-helpers";
import { ChangeRequestDetailPage } from "./ChangeRequestDetailPage";

const PROJECT_ID = "project-1";
const CR_ID = "cr-1";

const emptyTally: ChangeRequestVoteTally = { votes: [], approve_count: 0, reject_count: 0 };

/** Same role-permutation pinning as RequirementDetailPage.stories: `canDecide`, `canManageTasks` and `canVote` mirror `rbac.py`'s role hierarchy in JS for UI convenience only (see docs/decisions.md); these stories catch drift between the two instead of re-implementing the check. */
function mockChangeRequestDetailApis(
  myRoles: ProjectRole[], crOverrides: Parameters<typeof buildChangeRequest>[0] = {},
  extra: {
    linkedActionPreview?: RequirementAction;
    requirement?: Requirement;
    // REMOVE_LINK preview data.
    links?: RequirementLink[];
    // What approving would merge (the dialog's preview).
    mergePreview?: ProposedLinkPreview;
    // Review-stage tasks the request already has.
    tasks?: ChangeRequestTask[];
  } = {}
) {
  const cr = buildChangeRequest({ id: CR_ID, project_id: PROJECT_ID, ...crOverrides });
  const actionTypes = [buildActionType({ id: "at1", name: "Review" })];
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/end-state")) return buildEndState({ state: cr.status, kind: cr.status === "draft" ? "draft" : "under_review", can_abandon: cr.status === "draft" || cr.status === "under_review" });
    if (path.endsWith("/my-roles")) return { roles: myRoles };
    if (path.includes("archived=false")) return [buildProjectListItem({ id: PROJECT_ID, my_roles: myRoles })];
    if (path.endsWith(`/change-requests/${CR_ID}`)) return cr;
    if (path.endsWith("/comments")) return [];
    if (path.endsWith("/stages")) return [];
    if (path.includes("/activity")) return activityPage([]);
    if (path.includes("/link-graph")) return buildGraph([], { root: buildGraphNode({ type: "change_request", id: CR_ID, type_label: "Change request", label: "CR-001 Change", depth: 0 }) });
    if (path.endsWith("/tasks")) return extra.tasks ?? [];
    if (path.endsWith("/groups")) return [] as never;
    if (path.endsWith("/votes")) return emptyTally;
    if (path.endsWith("/link-merge-preview")) return extra.mergePreview ?? { rows: [] };
    if (cr.requirement_id && path.endsWith(`/requirements/${cr.requirement_id}/links`)) return extra.links ?? [];
    if (path.endsWith(`/requirements/${cr.requirement_id}`)) return extra.requirement ?? null;
    if (path.endsWith("/action-types")) return actionTypes;
    if (extra.linkedActionPreview && path.endsWith(`/actions/${extra.linkedActionPreview.id}`)) return extra.linkedActionPreview;
    if (path.endsWith(`/projects/${PROJECT_ID}`)) return { organization_id: "org-1" };
    if (path.includes("/users")) return [];
    throw new Error(`unmocked path: ${path}`);
  });
  spyOn(api, "post").mockResolvedValue(undefined);
  return cr;
}

const meta: Meta<typeof ChangeRequestDetailPage> = {
  title: "Pages/ChangeRequestDetailPage",
  component: ChangeRequestDetailPage,
  decorators: [
    withAuth(buildUser({ id: "user-1", display_name: "Alex Morgan" })),
    withRouter(`/projects/${PROJECT_ID}/change-requests/${CR_ID}`, "/projects/:projectId/change-requests/:crId"),
    withToast(),
  ],
};
export default meta;

type Story = StoryObj<typeof ChangeRequestDetailPage>;

/** submit/cancel aren't role-gated at all (project settings, not rbac,
 * control who may create one in the first place) — a draft CR offers the next step Under review and an Abandon row
 * regardless of role. */
export const DraftShowsSubmitAndCancel: Story = {
  beforeEach: () => {
    mockChangeRequestDetailApis(["member"], { status: "draft", proposed_name: "Add password reset flow" });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("heading", { name: "Add password reset flow" })).toBeInTheDocument());
    await expect(canvas.getByRole("button", { name: "Next step: Under review" })).toBeInTheDocument();
    await expect(await recordActionNames(canvas, "Change request")).toContain("Abandon");
    await expect(canvas.getByRole("link", { name: "← Change requests" })).toHaveAttribute("href", `/projects/${PROJECT_ID}/change-requests`);
  },
};

/** A record that cannot be loaded says so, instead of leaving the spinner up. */
export const UnavailableChangeRequestShowsNotFound: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockRejectedValue(new Error("Not found"));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Not found")).toBeInTheDocument());
  },
};

/** ADD_ACTION change requests show the proposed action's own
 * content instead of the modify/new-requirement field diff, and hide the
 * Target/Level badges (neither is meaningful for adding an action). */
export const AddActionShowsProposedActionContent: Story = {
  beforeEach: () => {
    mockChangeRequestDetailApis(["member"], {
      kind: "add_action", status: "under_review",
      proposed_action_title: "Verify audit log retention", proposed_action_description: "Full sweep, not a spot check.",
      proposed_action_type_id: "at1", reason: "found a gap during final review",
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Proposed action")).toBeInTheDocument());
    await expect(canvas.getByText("Verify audit log retention")).toBeInTheDocument();
    await expect(canvas.getByText("Full sweep, not a spot check.")).toBeInTheDocument();
    await expect(canvas.getByText("Review")).toBeInTheDocument();
    await expect(canvas.queryByText(/^Target:/)).not.toBeInTheDocument();
    await expect(canvas.queryByText(/^Level:/)).not.toBeInTheDocument();
  },
};

/** The proposed action's description is Markdown, shown formatted on the detail page, not as typed. */
export const AddActionDescriptionIsShownFormatted: Story = {
  beforeEach: () => {
    mockChangeRequestDetailApis(["member"], {
      kind: "add_action", status: "under_review",
      proposed_action_title: "Verify audit log retention", proposed_action_description: "A **full** sweep:\n\n- first\n- second",
      proposed_action_type_id: "at1", reason: "gap",
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Proposed action")).toBeInTheDocument());
    await waitFor(() => expect(canvas.getByText("full").tagName).toBe("STRONG"));
    await expect(canvas.getAllByRole("listitem").some((item) => item.textContent === "first")).toBe(true);
    await expect(canvas.queryByText(/\*\*/)).not.toBeInTheDocument();
  },
};

/** The link-existing-action half of ADD_ACTION shows which action is being
 * linked, resolved from `GET .../actions/{id}` rather than a bare id. */
export const AddActionShowsLinkedActionPreview: Story = {
  beforeEach: () => {
    const action = buildRequirementAction({ id: "action-9", unique_code: "ACT-009", title: "Existing security review" });
    mockChangeRequestDetailApis(
      ["member"],
      { kind: "add_action", status: "under_review", proposed_action_link_id: "action-9", reason: "this review already covers it" },
      { linkedActionPreview: action }
    );
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Linking existing action")).toBeInTheDocument());
    await expect(canvas.getByText("ACT-009 — Existing security review")).toBeInTheDocument();
  },
};

/** REMOVE_ACTION resolves like ADD_ACTION's link-existing preview (`unlink_action` is gated on the remove side as ADD_ACTION is on the add side) and also hides Target/Level. */
export const RemoveActionShowsLinkedActionPreview: Story = {
  beforeEach: () => {
    const action = buildRequirementAction({ id: "action-9", unique_code: "ACT-009", title: "Existing security review" });
    mockChangeRequestDetailApis(
      ["member"],
      { kind: "remove_action", status: "under_review", proposed_action_link_id: "action-9", reason: "superseded by a new review" },
      { linkedActionPreview: action }
    );
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Removing this action")).toBeInTheDocument());
    await expect(canvas.getByText("ACT-009 — Existing security review")).toBeInTheDocument();
    await expect(canvas.queryByText(/^Target:/)).not.toBeInTheDocument();
  },
};

/** ADD_LINK (an opt-in sibling of ADD_ACTION for `RequirementLink`) is the one-link case of the proposed-links mechanism: the request page lists the link as a modify or new request would, with the relationship read from the requirement's side. */
export const AddLinkShowsProposedLinkContent: Story = {
  beforeEach: () => {
    const requirement = buildRequirement({ id: "requirement-1", unique_code: "AUTH-001", name: "Users can reset their password" });
    mockChangeRequestDetailApis(
      ["member"],
      {
        kind: "add_link", status: "under_review", requirement_id: "requirement-1",
        proposed_links: [buildProposedLink()], proposed_link_count: 1,
        reason: "found during traceability review",
      },
      { requirement }
    );
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Proposed link")).toBeInTheDocument());
    await expect(canvas.getByText("AUTH-002 — Passwords expire after 90 days")).toBeInTheDocument();
    await expect(canvas.getByText("Depends on")).toBeInTheDocument();
    await expect(canvas.queryByText(/^Target:/)).not.toBeInTheDocument();
  },
};

/** A modify request lists the links it proposes beside its field changes, each with its outcome. */
export const ModifyRequestListsItsProposedLinks: Story = {
  beforeEach: () => {
    const requirement = buildRequirement({ id: "requirement-1", unique_code: "AUTH-001", name: "Users can reset their password" });
    mockChangeRequestDetailApis(
      ["member"],
      {
        kind: "modify_requirement", status: "approved", requirement_id: "requirement-1", changed_fields: ["name"],
        proposed_name: "Users can reset a password", decided_at: "2026-02-02T09:00:00Z",
        proposed_links: [
          buildProposedLink({ id: "pl1", outcome: "merged" }),
          buildProposedLink({ id: "pl2", other_label: "Audit log retention", other_type: "decision", other_type_label: "Decision", outcome: "declined" }),
          buildProposedLink({
            id: "pl3", other_label: null, other_type_label: "Decision", outcome: "skipped",
            outcome_reason: "You cannot view the linked record, so you cannot merge this link.",
          }),
        ],
        proposed_link_count: 3,
      },
      { requirement }
    );
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Proposed links")).toBeInTheDocument());
    await expect(canvas.getByText("Merged")).toBeInTheDocument();
    await expect(canvas.getByText("Left out")).toBeInTheDocument();
    await expect(canvas.getByText("Not valid")).toBeInTheDocument();
    await expect(canvas.getByText("A record you cannot see")).toBeInTheDocument();
    await expect(canvas.getByText(/cannot merge this link/)).toBeInTheDocument();
  },
};

/** Approving a request that proposes links opens the dialog: every valid link is ticked, one that
 * cannot be merged is disabled with its reason, and unticking one sends only the others' ids. */
export const ApprovingWithProposedLinksOpensTheMergeDialog: Story = {
  beforeEach: () => {
    const requirement = buildRequirement({ id: "requirement-1", unique_code: "AUTH-001", name: "Users can reset their password" });
    const links = [
      buildProposedLink({ id: "pl1" }),
      buildProposedLink({ id: "pl2", other_label: "Audit log retention", other_type: "decision", other_type_label: "Decision" }),
      buildProposedLink({ id: "pl3", other_label: "AUTH-003 — Lockout after five failures" }),
    ];
    mockChangeRequestDetailApis(
      ["project_manager"],
      {
        kind: "modify_requirement", status: "under_review", requirement_id: "requirement-1", changed_fields: ["name"],
        proposed_name: "Users can reset a password", proposed_links: links, proposed_link_count: 3,
      },
      {
        requirement,
        mergePreview: {
          rows: [
            { link: links[0], selectable: true, already_linked: false, reason: null },
            { link: links[1], selectable: true, already_linked: false, reason: null },
            { link: links[2], selectable: false, already_linked: true, reason: "These records are already linked this way." },
          ],
        },
      }
    );
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await promoteViaTrack(canvas, "Approved");
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Approve change request" }));
    const first = await dialog.findByRole("checkbox", { name: /Merge link: Depends on AUTH-002/ });
    await expect(first).toBeChecked();
    await expect(dialog.getByRole("checkbox", { name: /Merge link: Depends on AUTH-003/ })).toBeDisabled();
    await expect(dialog.getByText("Already linked, will be skipped")).toBeInTheDocument();
    await expect(dialog.getByRole("button", { name: "Approve and merge 2 links" })).toBeInTheDocument();

    await userEvent.click(dialog.getByRole("checkbox", { name: /Merge link: Depends on Audit log retention/ }));
    await userEvent.click(dialog.getByRole("button", { name: "Approve and merge 1 link" }));
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        expect.stringContaining("/decide"),
        expect.objectContaining({ approve: true, merge_link_ids: ["pl1"] })
      )
    );
  },
};

/** REMOVE_LINK resolves the existing `RequirementLink` being removed via
 * the same server-resolved `display_name`/other-requirement fields the
 * Links card on `RequirementDetailPage.tsx` already uses. */
export const RemoveLinkShowsExistingLinkPreview: Story = {
  beforeEach: () => {
    const requirement = buildRequirement({ id: "requirement-1", unique_code: "AUTH-001", name: "Users can reset their password" });
    const link: RequirementLink = {
      id: "link-1", source_requirement_id: "requirement-1", target_requirement_id: "requirement-2",
      link_type_id: "lt1", direction: "outgoing", display_name: "Depends on",
      other_requirement_id: "requirement-2", other_requirement_unique_code: "AUTH-002",
      other_requirement_name: "Passwords expire after 90 days",
    };
    mockChangeRequestDetailApis(
      ["member"],
      {
        kind: "remove_link", status: "under_review", requirement_id: "requirement-1",
        proposed_link_id: "link-1", reason: "link was created in error",
      },
      { requirement, links: [link] }
    );
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Removing this link")).toBeInTheDocument());
    await expect(canvas.getByText("Depends on — AUTH-002 — Passwords expire after 90 days")).toBeInTheDocument();
  },
};

/** A link to a record that is not a requirement is not in the requirement's own link list, so the server names it. */
export const RemoveLinkNamesALinkToAnotherRecordType: Story = {
  beforeEach: () => {
    const requirement = buildRequirement({ id: "requirement-1", unique_code: "AUTH-001", name: "Users can reset their password" });
    mockChangeRequestDetailApis(
      ["member"],
      {
        kind: "remove_link", status: "under_review", requirement_id: "requirement-1",
        proposed_link_id: "link-9", proposed_link_label: "Is affected by DEC-004 Use single sign-on",
        reason: "wrong decision",
      },
      { requirement, links: [] }
    );
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Removing this link")).toBeInTheDocument());
    await expect(canvas.getByText("Is affected by DEC-004 Use single sign-on")).toBeInTheDocument();
  },
};

/** Submitting shows a success toast (Principle 7, sixth-pass audit —
 * `act()` previously reloaded silently with no feedback at all). */
export const SubmitShowsToast: Story = {
  beforeEach: () => {
    mockChangeRequestDetailApis(["member"], { status: "draft", proposed_name: "Add password reset flow" });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await promoteViaTrack(canvas, "Under review");
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(expect.stringContaining("/submit")));
    await expect(within(document.body).getByText("Change request submitted")).toBeInTheDocument();
  },
};

/** Rejecting shows a success toast too — the audit specifically flagged
 * rejection as having *no* feedback of any kind before this pass. */
export const RejectShowsToast: Story = {
  beforeEach: () => {
    mockChangeRequestDetailApis(["project_manager"], { status: "under_review", proposed_name: "Add password reset flow" });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("button", { name: "Change request actions" })).toBeInTheDocument());
    await chooseRecordAction(canvas, "Change request", "Reject");
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(expect.stringContaining("/decide"), { approve: false, note: "" }));
    await expect(within(document.body).getByText("Change request rejected")).toBeInTheDocument();
  },
};

/** A project manager sees the next step Approved and a Reject row on a submitted CR — `canDecide`. */
export const SubmittedManagerCanDecide: Story = {
  beforeEach: () => {
    mockChangeRequestDetailApis(["project_manager"], { status: "under_review", proposed_name: "Add password reset flow" });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("button", { name: "Next step: Approved" })).toBeInTheDocument());
    await expect(await recordActionNames(canvas, "Change request")).toContain("Reject");
  },
};

/**
 * C-G-11: when a MODIFY_REQUIREMENT change request targets a completed requirement, a project manager sees a second
 * "Approve and clear completion" action beside the plain "Approve". Plain Approve leaves `is_completed` untouched
 * (the default carry-forward); the second button clears it via `clear_completion: true`. Neither button appears for a
 * target that is not completed (`SubmittedManagerCanDecide` above pins the single-button default).
 */
export const SubmittedManagerSeesClearCompletionOptionForCompletedTarget: Story = {
  beforeEach: () => {
    const requirement = buildRequirement({
      id: "requirement-1", project_id: PROJECT_ID, status: "approved",
      is_completed: true, completed_at: "2026-02-01T09:00:00Z", completed_by: "user-2",
    });
    mockChangeRequestDetailApis(
      ["project_manager"],
      { kind: "modify_requirement", status: "under_review", requirement_id: "requirement-1", changed_fields: ["reasoning"], proposed_reasoning: "Tighten the wording." },
      { requirement }
    );
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("button", { name: "Next step: Approved" })).toBeInTheDocument());
    await expect(await recordActionNames(canvas, "Change request")).toContain("Approve and clear completion");
  },
};

/** Approving with the "Approve and clear completion" button sends
 * `clear_completion: true` in the decide payload. */
export const ApproveAndClearCompletionSendsFlag: Story = {
  beforeEach: () => {
    const requirement = buildRequirement({
      id: "requirement-1", project_id: PROJECT_ID, status: "approved",
      is_completed: true, completed_at: "2026-02-01T09:00:00Z", completed_by: "user-2",
    });
    mockChangeRequestDetailApis(
      ["project_manager"],
      { kind: "modify_requirement", status: "under_review", requirement_id: "requirement-1", changed_fields: ["reasoning"], proposed_reasoning: "Tighten the wording." },
      { requirement }
    );
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("button", { name: "Change request actions" })).toBeInTheDocument());
    await chooseRecordAction(canvas, "Change request", "Approve and clear completion");
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        expect.stringContaining("/decide"),
        expect.objectContaining({ approve: true, clear_completion: true })
      )
    );
  },
};

/** A stakeholder cannot decide, but can cast an advisory vote — `canVote`
 * includes stakeholder even though `canDecide` doesn't. */
export const SubmittedStakeholderCanVoteNotDecide: Story = {
  beforeEach: () => {
    mockChangeRequestDetailApis(["stakeholder"], { status: "under_review", proposed_name: "Add password reset flow" });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("button", { name: "Vote to approve" })).toBeInTheDocument());
    await expect(canvas.queryByRole("button", { name: "Next step: Approved" })).not.toBeInTheDocument();
  },
};

/** A plain member can neither decide nor vote. */
export const SubmittedMemberCannotDecideOrVote: Story = {
  beforeEach: () => {
    mockChangeRequestDetailApis(["member"], { status: "under_review", proposed_name: "Add password reset flow" });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("button", { name: "Change request actions" })).toBeInTheDocument());
    await expect(await recordActionNames(canvas, "Change request")).toContain("Abandon");
    await expect(canvas.queryByRole("button", { name: "Next step: Approved" })).not.toBeInTheDocument();
    await expect(canvas.getByRole("img", { name: "You do not have permission to promote this record to Approved." })).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Vote to approve" })).not.toBeInTheDocument();
  },
};

/** A task assigned to a group shows the group's name and kind, and it is only tickable when the server says the
 * requesting user may mark it done (a member of the group), not by comparing user ids in the browser. */
export const GroupAssignedTasksFollowTheServersSaidCanMarkDone: Story = {
  beforeEach: () => {
    const group = { type: "org_group" as const, id: "group-1", label: "Review Board", member_count: 4, exists: true };
    const task = { id: "t1", change_request_id: CR_ID, due_date: null, is_done: false, completed_at: null, created_by: "user-1", created_at: "2026-01-10T09:00:00Z" };
    mockChangeRequestDetailApis(["stakeholder"], { status: "under_review" }, {
      tasks: [
        { ...task, id: "t1", description: "Mine via the group", assignee: group, can_mark_done: true },
        { ...task, id: "t2", description: "Someone else's", assignee: { ...group, id: "group-2", label: "Other Board" }, can_mark_done: false },
      ],
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Mine via the group")).toBeInTheDocument());
    await expect(canvas.getByText("Review Board")).toBeInTheDocument();
    await expect(canvas.getAllByText(/Organisation group/).length).toBeGreaterThan(0);
    const [mine, others] = canvas.getAllByRole("checkbox");
    await expect(mine).toBeEnabled();
    await expect(others).toBeDisabled();
  },
};

/** `canManageTasks` includes project_administrator, not just manager. */
export const ProjectAdministratorCanAddTask: Story = {
  beforeEach: () => {
    mockChangeRequestDetailApis(["project_administrator"], { status: "under_review", proposed_name: "Add password reset flow" });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByPlaceholderText("Description")).toBeInTheDocument());
    await userEvent.type(canvas.getByPlaceholderText("Description"), "Confirm rollout with support team");
    await userEvent.click(canvas.getByRole("button", { name: "New task" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(expect.stringContaining("/tasks"), {
      description: "Confirm rollout with support team", assignee: null,
    }));
  },
};

/** MODIFY_REQUIREMENT change requests render only the fields they propose to change (`changed_fields`), as ChangeRequestsPage's "ticking pre-fills, unticked is never shown" rule (help/03-change-requests.md). */
export const ModifyRequirementShowsOnlyChangedFields: Story = {
  beforeEach: () => {
    mockChangeRequestDetailApis(["project_manager"], {
      kind: "modify_requirement",
      status: "under_review",
      requirement_id: "requirement-1",
      changed_fields: ["reasoning"],
      proposed_reasoning: "Locked users need a 24-hour recovery window instead of 1 hour.",
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Fields to change")).toBeInTheDocument());
    await expect(canvas.getByText("Locked users need a 24-hour recovery window instead of 1 hour.")).toBeInTheDocument();
    await expect(canvas.queryByText("Proposed name")).not.toBeInTheDocument();
  },
};

/** A proposed Markdown value reads as formatted text with its equations drawn, never as raw marks. */
export const ProposedTextIsFormatted: Story = {
  beforeEach: () => {
    mockChangeRequestDetailApis(["project_manager"], {
      kind: "modify_requirement", status: "under_review", requirement_id: "requirement-1",
      changed_fields: ["reasoning"], proposed_reasoning: "The **target** follows from \\(t \\geq 42\\) minutes.",
    });
  },
  play: async ({ canvasElement }) => {
    const bold = await within(canvasElement).findByText("target");
    await expect(bold.tagName).toBe("STRONG");
    await waitFor(() => expect(canvasElement.querySelector(".katex")).toBeTruthy());
    await expect(canvasElement).not.toHaveTextContent("**target**");
  },
};

export const VoteCommentsModal: Story = {
  beforeEach: () => {
    const cr = buildChangeRequest({ id: CR_ID, project_id: PROJECT_ID, status: "under_review", proposed_name: "Add password reset flow" });
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/my-roles")) return { roles: ["project_manager"] };
      if (path.includes("archived=false")) return [buildProjectListItem({ id: PROJECT_ID, my_roles: ["project_manager"] })];
      if (path.endsWith(`/change-requests/${CR_ID}`)) return cr;
      if (path.endsWith("/votes")) {
        return {
          votes: [{ id: "v1", change_request_id: CR_ID, user_id: "user-2", vote: "approve", comment: "Looks safe.", voted_at: "2026-02-01T09:00:00Z" }],
          approve_count: 1,
          reject_count: 0,
        } satisfies ChangeRequestVoteTally;
      }
      if (path.includes("/link-graph")) return buildGraph();
      if (path.includes("/activity")) return activityPage([]);
      if (path.endsWith("/comments") || path.endsWith("/stages") || path.endsWith("/tasks")) return [];
      if (path.endsWith(`/requirements/${cr.requirement_id}`)) return null;
      if (path.endsWith(`/projects/${PROJECT_ID}`)) return { organization_id: "org-1" };
      if (path.includes("/users")) return [];
      throw new Error(`unmocked path: ${path}`);
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("button", { name: /View comments/ })).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: /View comments/ }));
    const modal = within(document.body).getByRole("dialog");
    await expect(within(modal).getByText("Looks safe.")).toBeInTheDocument();
  },
};

export const LightTheme: Story = { ...SubmittedManagerCanDecide, globals: { theme: "light" } };
export const DarkTheme: Story = { ...SubmittedManagerCanDecide, globals: { theme: "dark" } };
