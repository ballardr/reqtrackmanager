import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../api/client";
import type { ActionTypeDefinition, OrgUser, Requirement, RequirementAction } from "../api/types";
import {
  buildActionType,
  buildComment,
  buildRequirement,
  buildRequirementAction,
  buildUser,
  withAuth,
  withRouter,
  withToast,
} from "../testing/storybook-helpers";
import { buildGraph, buildGraphNode } from "../testing/artefactLinksFixtures";
import { ActionDetailPage } from "./ActionDetailPage";
import { chooseRecordAction, recordActionNames } from "../testing/recordActions";

const PROJECT_ID = "project-1";
const ACTION_ID = "action-1";

const actionTypes: ActionTypeDefinition[] = [
  buildActionType({ id: "at1", name: "Review" }),
  buildActionType({ id: "at2", name: "Test" }),
];
const requirement: Requirement = buildRequirement({ id: "req1", unique_code: "AUTH-LOG-001" });
const orgUser: OrgUser = {
  user_id: "user-1", email: "alex@example.com", display_name: "Alex Morgan", is_active: true,
  is_archived: false, roles: ["member"], display_name_locked: false, last_login_at: null, is_2fa_enabled: false, module_roles: [], custom_roles: [],
};

function mockActionDetailApis(action: RequirementAction) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith(`/actions/${ACTION_ID}`)) return action;
    if (path.includes("/action-types")) return actionTypes;
    if (path.endsWith(`/actions/${ACTION_ID}/comments`)) return [buildComment({ author_display_name: "Jamie Lee" })];
    if (path.endsWith(`/actions/${ACTION_ID}/files`)) return [];
    if (path.endsWith(`/actions/${ACTION_ID}/requirements`)) return [{ id: requirement.id, unique_code: requirement.unique_code, name: requirement.name }];
    if (path.includes(`/artefacts/requirement_action/${ACTION_ID}/link-graph`)) {
      const node = buildGraphNode({
        type: "requirement", id: requirement.id, type_label: "Requirement", label: `${requirement.unique_code} ${requirement.name}`,
        status: "approved",
      });
      return buildGraph([[node, { phrase: null, dedicated: true }]]);
    }
    if (path.endsWith(`/projects/${PROJECT_ID}`)) return { organization_id: "org-1" };
    if (path.endsWith("/groups")) return [] as never;
    if (path.includes("/users")) return [orgUser];
    throw new Error(`unmocked path: ${path}`);
  });
}

const meta: Meta<typeof ActionDetailPage> = {
  title: "Pages/ActionDetailPage",
  component: ActionDetailPage,
  decorators: [
    withAuth(buildUser({ id: "user-1", display_name: "Alex Morgan" })),
    withRouter(`/projects/${PROJECT_ID}/actions/${ACTION_ID}`, "/projects/:projectId/actions/:actionId"),
    withToast(),
  ],
};
export default meta;

type Story = StoryObj<typeof ActionDetailPage>;

/** A group assignee shows its name, kind and member count, and saving sends it back as a typed principal. */
export const GroupAssigneeIsShownAndSavedAsAPrincipal: Story = {
  beforeEach: () => {
    mockActionDetailApis(buildRequirementAction({
      id: ACTION_ID, title: "Review password reset flow", action_type_id: "at1",
      assignee: { type: "org_group", id: "group-1", label: "QA Team", member_count: 3, exists: true },
    }));
    spyOn(api, "patch").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("QA Team")).toBeInTheDocument());
    await expect(canvas.getByText("Organisation group, 3 members")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith(
      `/api/v1/projects/${PROJECT_ID}/actions/${ACTION_ID}`,
      expect.objectContaining({ assignee: { type: "org_group", id: "group-1" } }),
    ));
  },
};

export const PendingActionWithLinkedRequirement: Story = {
  beforeEach: () => {
    mockActionDetailApis(buildRequirementAction({ id: ACTION_ID, title: "Review password reset flow", action_type_id: "at1" }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("heading", { name: /Review password reset flow/ })).toBeInTheDocument());
    await expect((await canvas.findAllByText(/AUTH-LOG-001/)).length).toBeGreaterThan(0);
    await expect(await canvas.findByLabelText(/^Result for /)).toHaveValue("none");
    // Linked requirements come from the Links panel's graph in one call, not one request per
    // requirement in the project; the membership link is structural, so it cannot be removed here.
    await expect(api.get).toHaveBeenCalledWith(
      `/api/v1/projects/${PROJECT_ID}/artefacts/requirement_action/${ACTION_ID}/link-graph?depth=1&direction=both`
    );
    await expect(api.get).not.toHaveBeenCalledWith(expect.stringMatching(/\/requirements\/[^/]+\/actions$/));
    await expect(canvas.queryByRole("button", { name: /Remove link/ })).not.toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: "← Actions" })).toHaveAttribute("href", `/projects/${PROJECT_ID}/actions`);
  },
};

/** A record that cannot be loaded says so, instead of leaving the spinner up. */
export const UnavailableActionShowsNotFound: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockRejectedValue(new Error("Not found"));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Not found")).toBeInTheDocument());
  },
};

/** Choosing Failed for a requirement records that result for it, through the results route. */
export const RecordFailedResult: Story = {
  beforeEach: () => {
    mockActionDetailApis(buildRequirementAction({ id: ACTION_ID, title: "Test 2FA enrolment", action_type_id: "at2" }));
    spyOn(api, "put").mockResolvedValue(buildRequirementAction({ id: ACTION_ID, results: [], result_summary: { uses: 1, recorded: 1, passed: 0, failed: 1 } }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const select = await canvas.findByLabelText(/^Result for /);
    await userEvent.selectOptions(select, "failed");
    await waitFor(() =>
      expect(api.put).toHaveBeenCalledWith(
        `/api/v1/projects/${PROJECT_ID}/actions/${ACTION_ID}/results`,
        { requirement_id: requirement.id, result: "failed", note: null },
      )
    );
  },
};

/** Archiving opens the shared `ConfirmDialog`, then shows a success toast
 * (Principle 7 — "every mutation ends with feedback") and reloads in
 * place, matching `RequirementDetailPage`'s archive behaviour. */
export const ArchivingConfirmsAndShowsToast: Story = {
  beforeEach: () => {
    mockActionDetailApis(buildRequirementAction({ id: ACTION_ID, title: "Review password reset flow", action_type_id: "at1" }));
    spyOn(api, "post").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("button", { name: "Action actions" })).toBeInTheDocument());
    await chooseRecordAction(canvas, "Action", "Archive");

    const dialog = within(document.body).getByRole("dialog", { name: "Archive this action?" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Archive" }));

    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(`/api/v1/projects/${PROJECT_ID}/actions/${ACTION_ID}/archive`)
    );
    await expect(within(document.body).getByText("Action archived")).toBeInTheDocument();
  },
};

export const ArchivedActionIsReadOnly: Story = {
  beforeEach: () => {
    mockActionDetailApis(
      buildRequirementAction({ id: ACTION_ID, title: "Archived action", action_type_id: "at1", is_archived: true, archived_at: "2026-02-01T00:00:00Z" })
    );
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByLabelText("Title")).toBeDisabled());
    // Restore replaces Archive in the menu once archived.
    await expect(await recordActionNames(canvas, "Action")).toEqual(["Restore"]);
  },
};

/** Clicking Restore calls the `/unarchive` endpoint directly, with no `ConfirmDialog` (unlike Archive above, as `ProjectAdminPage.tsx`'s unarchive button), and shows a success toast. */
export const RestoreActionShowsToast: Story = {
  beforeEach: () => {
    mockActionDetailApis(
      buildRequirementAction({ id: ACTION_ID, title: "Archived action", action_type_id: "at1", is_archived: true, archived_at: "2026-02-01T00:00:00Z" })
    );
    spyOn(api, "post").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("button", { name: "Action actions" })).toBeInTheDocument());
    await chooseRecordAction(canvas, "Action", "Restore");

    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(`/api/v1/projects/${PROJECT_ID}/actions/${ACTION_ID}/unarchive`)
    );
    await expect(within(document.body).getByText("Action restored")).toBeInTheDocument();
  },
};

export const LightTheme: Story = { ...PendingActionWithLinkedRequirement, globals: { theme: "light" } };
export const DarkTheme: Story = { ...PendingActionWithLinkedRequirement, globals: { theme: "dark" } };
