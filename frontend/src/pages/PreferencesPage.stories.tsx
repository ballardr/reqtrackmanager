import type { Decorator, Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../api/client";
import type { MyMemberships, NotificationPreference, Organization, OrgUser, PersonalAccessToken, PersonalAccessTokenCreateResult } from "../api/types";
import { ThemeProvider } from "../context/ThemeContext";
import { buildProjectListItem, buildUser, withRouter, withStatefulAuth, withToast } from "../testing/storybook-helpers";
import { PreferencesPage } from "./PreferencesPage";

const org: Organization = {
  id: "org-1", name: "Acme Corp", created_at: "2026-01-01T00:00:00Z", logo_file_id: null,
  default_template_project_id: null, login_background_file_id: null, slug: "acme", is_active: true,
  disabled_at: null, accent_color_hex: null, logo_band_color_hex: null, logo_band_text_color_hex: null, footer_position: null, report_accent_color_hex: null, report_include_logo: true, header_title: null,
  email_footer_company_name: null, email_footer_website: null, email_footer_address: null,
  code: "ACME", project_code_policy: { kind: "alphanumeric", min_length: 2, max_length: 6, assignment: "auto", locked: false }, enforce_code_everywhere: false,
  force_require_change_request_for_approved_links: false,
  allow_ai_approvals: false,
};

const notificationPrefs: NotificationPreference[] = [
  { type: "comment_added", ui_enabled: true, email_enabled: true },
  { type: "change_request_submitted", ui_enabled: true, email_enabled: false },
  // A module-registered type: not in the core string table, so it is labelled by the backend.
  { type: "risk_review_due", label: "Risk review due soon", ui_enabled: true, email_enabled: true },
];

const myMemberships: MyMemberships = {
  organizations: [
    {
      organization_id: "org-1", organization_name: "Acme Corp", org_roles: ["org_admin"],
      groups: [
        { id: "g1", name: "Engineering", direct: true },
        { id: "g2", name: "Platform", direct: false },
      ],
      projects: [{ id: "p1", name: "Atlas Platform", roles: ["project_manager"] }],
    },
  ],
};

function mockPreferencesApis(userId: string, opts: { pats?: PersonalAccessToken[]; creatableOrgs?: Organization[]; roles?: OrgUser["roles"] } = {}) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.includes("/notifications/preferences")) return notificationPrefs;
    if (path.includes("archived=false")) return [buildProjectListItem({ id: "p1", organization_id: "org-1", name: "Atlas Platform" })];
    // Must precede the generic "/me/pats" check, whose `.includes` would also match this path.
    if (path.includes("/me/pats/max-lifetime")) return { max_expires_at: "2027-01-01T00:00:00Z" };
    if (path.includes("/me/pats")) return opts.pats ?? [];
    if (path === "/api/v1/orgs?mine=true") return opts.creatableOrgs ?? [org];
    if (path === "/api/v1/orgs") return [org];
    if (path.includes("/auth/me/memberships")) return myMemberships;
    if (path.includes("/users")) return [{ user_id: userId, email: "alex@example.com", display_name: "Alex Morgan", is_active: true, is_archived: false, roles: opts.roles ?? ["org_admin"], display_name_locked: false, last_login_at: null, is_2fa_enabled: false, module_roles: [], custom_roles: [] }] satisfies OrgUser[];
    throw new Error(`unmocked path: ${path}`);
  });
}

const withThemeProvider: Decorator = (Story) => <ThemeProvider>{Story()}</ThemeProvider>;

const meta: Meta<typeof PreferencesPage> = {
  title: "Pages/PreferencesPage",
  component: PreferencesPage,
  decorators: [withStatefulAuth(buildUser({ id: "user-1", display_name: "Alex Morgan" })), withThemeProvider, withRouter("/preferences", "/preferences/:group?"), withToast()],
};
export default meta;

type Story = StoryObj<typeof PreferencesPage>;

export const ProfileTabSave: Story = {
  beforeEach: () => {
    mockPreferencesApis("user-1");
    spyOn(api, "patch").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByLabelText("Display name")).toHaveValue("Alex Morgan");
    await userEvent.clear(canvas.getByLabelText("Display name"));
    await userEvent.type(canvas.getByLabelText("Display name"), "Alexis Morgan");
    await userEvent.click(canvas.getByRole("button", { name: "Save preferences" }));
    await waitFor(() =>
      expect(api.patch).toHaveBeenCalledWith(
        "/api/v1/auth/me/preferences",
        expect.objectContaining({ display_name: "Alexis Morgan" })
      )
    );
    await expect(await within(document.body).findByText("Preferences saved.")).toBeInTheDocument();
  },
};

const refreshAfterAvatar = fn(async () => {});

/** A person with a picture removes it: the control asks first (Tier 1), calls the removal and confirms with a toast. */
export const ProfileTabRemovesAvatar: Story = {
  decorators: [withStatefulAuth(buildUser({ id: "user-1", display_name: "Alex Morgan", avatar_file_id: "file-1" }), { refreshUser: refreshAfterAvatar })],
  beforeEach: () => {
    mockPreferencesApis("user-1");
    spyOn(api, "delete").mockResolvedValue(buildUser({ id: "user-1", avatar_file_id: null }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Remove avatar" }));
    const dialog = within(await screen.findByRole("dialog"));
    await expect(api.delete).not.toHaveBeenCalled();
    await userEvent.click(dialog.getByRole("button", { name: "Remove avatar" }));
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith("/api/v1/auth/me/avatar"));
    await waitFor(() => expect(refreshAfterAvatar).toHaveBeenCalled());
    await expect(await screen.findByText("Avatar removed.")).toBeInTheDocument();
  },
};

/** Cancelling the confirmation keeps the picture; a person with no picture is offered no removal control. */
export const ProfileTabKeepsAvatarOnCancel: Story = {
  decorators: [withStatefulAuth(buildUser({ id: "user-1", display_name: "Alex Morgan", avatar_file_id: "file-1" }))],
  beforeEach: () => {
    mockPreferencesApis("user-1");
    spyOn(api, "delete").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Remove avatar" }));
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await expect(api.delete).not.toHaveBeenCalled();
  },
};

/** Without a picture there is nothing to remove. */
export const ProfileTabNoAvatarNoRemoval: Story = {
  beforeEach: () => mockPreferencesApis("user-1"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByLabelText("Display name")).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Remove avatar" })).not.toBeInTheDocument();
  },
};

/** The optional name parts are saved with the profile; they feed the handle in each organisation. */
export const ProfileTabNameParts: Story = {
  beforeEach: () => {
    mockPreferencesApis("user-1");
    spyOn(api, "patch").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.type(canvas.getByLabelText("Given name"), "Alex");
    await userEvent.type(canvas.getByLabelText("Family name"), "Morgan");
    await userEvent.click(canvas.getByRole("button", { name: "Save preferences" }));
    await waitFor(() =>
      expect(api.patch).toHaveBeenCalledWith(
        "/api/v1/auth/me/preferences",
        expect.objectContaining({ given_name: "Alex", family_name: "Morgan" })
      )
    );
  },
};

/** Project codes inside a project are on by default; the viewer can turn them off. */
export const ProfileTabProjectCodePreference: Story = {
  beforeEach: () => mockPreferencesApis("user-1"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const toggle = canvas.getByRole("checkbox", { name: "Show the project code on record codes" });
    await expect(toggle).toBeChecked();
    await userEvent.click(toggle);
    await expect(toggle).not.toBeChecked();
  },
};

const secondOrg: Organization = { ...org, id: "org-2", name: "Beta Inc", slug: "beta", code: "BETA" };

/** With one organisation there is nothing to choose, so the control is absent. */
export const DefaultNewProjectOrgAbsentForOneOrganisation: Story = {
  beforeEach: () => mockPreferencesApis("user-1"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByLabelText("Default list scope")).toBeInTheDocument();
    await expect(canvas.queryByLabelText("Default organisation for new projects")).not.toBeInTheDocument();
  },
};

/** With several organisations the person picks one, and "None" restores the first-in-list start. */
export const DefaultNewProjectOrgIsChosenAndCleared: Story = {
  beforeEach: () => mockPreferencesApis("user-1", { creatableOrgs: [org, secondOrg] }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const select = (await canvas.findByLabelText("Default organisation for new projects")) as HTMLSelectElement;
    await expect(select.value).toBe("");
    await userEvent.selectOptions(select, "org-2");
    await waitFor(() => expect(select.value).toBe("org-2"));
    await userEvent.selectOptions(select, "");
    await waitFor(() => expect(select.value).toBe(""));
  },
};

export const SecurityTabChangePassword: Story = {
  beforeEach: () => {
    mockPreferencesApis("user-1");
    spyOn(api, "post").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("link", { name: "Security" }));
    // "Change password" is an expanded `variant="plain"` CollapsibleSection, so no click is needed.
    await userEvent.type(canvas.getByLabelText("Current password"), "old-password");
    await userEvent.type(canvas.getByLabelText("New password"), "new-password-123");
    await userEvent.click(canvas.getByRole("button", { name: "Change password" }));
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith("/api/v1/auth/change-password", {
        current_password: "old-password",
        new_password: "new-password-123",
      })
    );
  },
};

export const SecurityTabStart2FAEnrollment: Story = {
  beforeEach: () => {
    mockPreferencesApis("user-1");
    spyOn(api, "post").mockResolvedValue({ secret: "ABCD1234", qr_code_png_base64: "" });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("link", { name: "Security" }));
    await expect(canvas.getByText("Not enabled")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("switch", { name: "Enable 2FA" }));
    await waitFor(() => expect(canvas.getByText(/Scan this QR code/)).toBeInTheDocument());
    await expect(canvas.getByLabelText("Confirm code")).toBeInTheDocument();
  },
};

export const AccessTabShowsOrgsAndProjects: Story = {
  beforeEach: () => mockPreferencesApis("user-1"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("link", { name: "Your access" }));
    await waitFor(() => expect(canvas.getByText("Acme Corp")).toBeInTheDocument());
    await expect(canvas.getByRole("link", { name: "Manage organisation" })).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: "Atlas Platform" })).toBeInTheDocument();
    await waitFor(() => expect(canvas.getByText("Engineering")).toBeInTheDocument());
    await expect(canvas.getByText("Platform")).toBeInTheDocument();
    await expect(canvas.getByText("(via a nested group)")).toBeInTheDocument();
  },
};

/** "Leave organisation" (the person's own membership) asks a Tier 1 `ConfirmDialog` and ends with a `Toast`. */
export const AccessTabLeaveOrganisationConfirms: Story = {
  beforeEach: () => {
    mockPreferencesApis("user-1");
    spyOn(api, "delete").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("link", { name: "Your access" }));
    await waitFor(() => expect(canvas.getByText("Acme Corp")).toBeInTheDocument());

    await userEvent.click(canvas.getByRole("button", { name: "Leave Acme Corp" }));
    const dialog = within(document.body).getByRole("dialog", { name: "Leave Acme Corp?" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Leave" }));

    await waitFor(() => expect(api.delete).toHaveBeenCalledWith("/api/v1/orgs/org-1/membership"));
    // Principle 7 — every mutation ends with feedback.
    await expect(within(document.body).getByText("Left organisation")).toBeInTheDocument();
  },
};

/** Cancelling the confirm dialog leaves membership untouched. */
export const AccessTabLeaveOrganisationCancel: Story = {
  beforeEach: () => {
    mockPreferencesApis("user-1");
    spyOn(api, "delete").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("link", { name: "Your access" }));
    await waitFor(() => expect(canvas.getByText("Acme Corp")).toBeInTheDocument());

    await userEvent.click(canvas.getByRole("button", { name: "Leave Acme Corp" }));
    const dialog = within(document.body).getByRole("dialog", { name: "Leave Acme Corp?" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));

    await expect(within(document.body).queryByRole("dialog")).not.toBeInTheDocument();
    await expect(api.delete).not.toHaveBeenCalled();
    await expect(canvas.getByText("Acme Corp")).toBeInTheDocument();
  },
};

export const PatsTabNoneYet: Story = {
  beforeEach: () => mockPreferencesApis("user-1", { pats: [] }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("link", { name: "Personal access tokens" }));
    await waitFor(() => expect(canvas.getByText("You have not created any Personal access tokens yet.")).toBeInTheDocument());
  },
};

/** An organisation administrator is told where a service user's tokens are issued, with a link to that organisation's Users list. */
export const PatsTabPointsAdministratorsToServiceUsers: Story = {
  beforeEach: () => mockPreferencesApis("user-1", { pats: [] }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("link", { name: "Personal access tokens" }));
    await expect(await canvas.findByText(/belongs to a service user/)).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: "Acme Corp" })).toHaveAttribute("href", "/orgs/org-1/admin/users");
  },
};

/** A member who administers no organisation sees no such line: they cannot issue a service user's token. */
export const PatsTabNoServiceUserNoteForMembers: Story = {
  beforeEach: () => mockPreferencesApis("user-1", { pats: [], roles: ["member"] }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("link", { name: "Personal access tokens" }));
    await waitFor(() => expect(canvas.getByText("You have not created any Personal access tokens yet.")).toBeInTheDocument());
    // The note depends on the memberships read, so wait for that read to finish before asserting its absence.
    await waitFor(() => expect(api.get).toHaveBeenCalledWith("/api/v1/orgs/org-1/users"));
    await new Promise((resolve) => setTimeout(resolve, 50));
    await expect(canvas.queryByText(/belongs to a service user/)).not.toBeInTheDocument();
  },
};

export const PatsTabCreateToken: Story = {
  beforeEach: () => {
    mockPreferencesApis("user-1", { pats: [] });
    spyOn(api, "post").mockResolvedValue({
      id: "pat-1", name: "MCP server", token: "rtm_pat_abc123", token_prefix: "rtm_pat_",
      allowed_organizations: [{ id: "org-1", name: "Acme Corp" }], allowed_projects: [],
      expires_at: "2027-01-01T00:00:00Z", created_at: "2026-01-01T00:00:00Z",
    } satisfies PersonalAccessTokenCreateResult);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("link", { name: "Personal access tokens" }));
    // The create form is a `Modal` portalled to `document.body`.
    await userEvent.click(canvas.getByRole("button", { name: "New personal access token" }));
    const dialog = within(document.body).getByRole("dialog", { name: "New personal access token" });
    await waitFor(() => expect(within(dialog).getByPlaceholderText('e.g. "MCP server"')).toBeInTheDocument());
    await userEvent.type(within(dialog).getByPlaceholderText('e.g. "MCP server"'), "MCP server");
    // The organisation checklist fills asynchronously from each organisation's membership fetch.
    await waitFor(() => expect(within(dialog).getByLabelText("Acme Corp")).toBeInTheDocument(), { timeout: 3000 });
    await userEvent.click(within(dialog).getByLabelText("Acme Corp"));
    await userEvent.click(within(dialog).getByRole("button", { name: "Create token" }));
    await waitFor(() => expect(within(document.body).queryByRole("dialog")).not.toBeInTheDocument());
    await waitFor(() => expect(canvas.getByText("Token created")).toBeInTheDocument());
    await expect(canvas.getByText("rtm_pat_abc123")).toBeInTheDocument();
  },
};

/** A notification type a module registered (not in the core string table) is listed under the label the backend sent. */
export const NotificationsTabLabelsModuleTypes: Story = {
  beforeEach: () => mockPreferencesApis("user-1"),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("link", { name: "Notification preferences" }));
    await waitFor(() => expect(canvas.getByText("Risk review due soon")).toBeInTheDocument());
    await expect(canvas.getByText("New comment on a record you follow, own or commented on")).toBeInTheDocument();
  },
};

const onePat: PersonalAccessToken = {
  id: "pat-1", name: "MCP server", token_prefix: "rtm_pat_abcd",
  allowed_organizations: [{ id: "org-1", name: "Acme Corp" }], allowed_projects: [],
  expires_at: "2027-01-01T00:00:00Z", revoked_at: null, last_used_at: null, created_at: "2026-01-01T00:00:00Z",
};

/** Revoking a token opens the shared `ConfirmDialog`, then shows a success toast. */
export const PatsTabRevokeConfirms: Story = {
  beforeEach: () => {
    mockPreferencesApis("user-1", { pats: [onePat] });
    spyOn(api, "delete").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("link", { name: "Personal access tokens" }));
    await waitFor(() => expect(canvas.getByText("MCP server")).toBeInTheDocument());

    await userEvent.click(canvas.getByRole("button", { name: "Revoke" }));
    const dialog = within(document.body).getByRole("dialog", { name: "Revoke this token?" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Revoke" }));

    await waitFor(() => expect(api.delete).toHaveBeenCalledWith("/api/v1/me/pats/pat-1"));
    await expect(within(document.body).getByText("Token revoked")).toBeInTheDocument();
  },
};

/** Cancelling the revoke confirmation leaves the token untouched. */
export const PatsTabRevokeCancelled: Story = {
  beforeEach: () => {
    mockPreferencesApis("user-1", { pats: [onePat] });
    spyOn(api, "delete").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("link", { name: "Personal access tokens" }));
    await waitFor(() => expect(canvas.getByText("MCP server")).toBeInTheDocument());

    await userEvent.click(canvas.getByRole("button", { name: "Revoke" }));
    const dialog = within(document.body).getByRole("dialog", { name: "Revoke this token?" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));

    await expect(within(document.body).queryByRole("dialog")).not.toBeInTheDocument();
    await expect(api.delete).not.toHaveBeenCalled();
  },
};

export const PatsTabCreateRequiresOrg: Story = {
  beforeEach: () => mockPreferencesApis("user-1", { pats: [] }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("link", { name: "Personal access tokens" }));
    await userEvent.click(canvas.getByRole("button", { name: "New personal access token" }));
    const dialog = within(document.body).getByRole("dialog", { name: "New personal access token" });
    await waitFor(() => expect(within(dialog).getByRole("button", { name: "Create token" })).toBeInTheDocument());
    await userEvent.click(within(dialog).getByRole("button", { name: "Create token" }));
    await waitFor(() => expect(within(dialog).getByText("Select at least one organisation.")).toBeInTheDocument());
  },
};

/** Cancelling the "New personal access token" modal creates nothing. */
export const PatsTabCreateModalCancel: Story = {
  beforeEach: () => {
    mockPreferencesApis("user-1", { pats: [] });
    spyOn(api, "post").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("link", { name: "Personal access tokens" }));
    await userEvent.click(canvas.getByRole("button", { name: "New personal access token" }));
    const dialog = within(document.body).getByRole("dialog", { name: "New personal access token" });
    await userEvent.type(within(dialog).getByPlaceholderText('e.g. "MCP server"'), "Discarded token");
    await userEvent.click(within(dialog).getByRole("button", { name: "Close" }));
    await userEvent.click(within(document.body).getByRole("button", { name: "Discard changes" }));

    await expect(within(document.body).queryByRole("dialog")).not.toBeInTheDocument();
    await expect(api.post).not.toHaveBeenCalled();
  },
};

export const NotificationsTabToggleAndSave: Story = {
  beforeEach: () => {
    mockPreferencesApis("user-1");
    spyOn(api, "put").mockResolvedValue(undefined);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("link", { name: "Notification preferences" }));
    await waitFor(() => expect(canvas.getByRole("button", { name: "Save preferences" })).toBeInTheDocument());
    await expect(canvas.getByRole("button", { name: "Save preferences" })).toBeDisabled();
    const [firstCheckbox] = canvas.getAllByRole("checkbox");
    await userEvent.click(firstCheckbox);
    await expect(canvas.getByRole("button", { name: "Save preferences" })).toBeEnabled();
    await userEvent.click(canvas.getByRole("button", { name: "Save preferences" }));
    await waitFor(() => expect(api.put).toHaveBeenCalled());
  },
};

export const LightTheme: Story = { ...ProfileTabSave, globals: { theme: "light" } };
export const DarkTheme: Story = { ...ProfileTabSave, globals: { theme: "dark" } };
