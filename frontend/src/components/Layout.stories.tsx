import type { Decorator, Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";
import { page } from "vitest/browser";

import { api } from "../api/client";
import type { ProjectMemberRoleVisibility } from "../api/memberRoleVisibility";
import type { ClientConfig, ManagedGroup, ModuleNavEntry, Organization, Project, ProjectListItem, PublicPolicy, ServerAccess, ServerSettings, SystemVersion } from "../api/types";
import { ThemeProvider } from "../context/ThemeContext";
import { groupedModules } from "../testing/navGroupFixtures";
import { buildProjectVisibility } from "../testing/memberRoleVisibilityFixtures";
import { buttonChromeViolations } from "../testing/buttonChrome";
import { roundButtonViolations } from "../testing/roundButtons";
import { buildProject, buildPublicPolicy, buildUser, withAuth, withRouter, withStatefulAuth } from "../testing/storybook-helpers";
import { Layout } from "./Layout";

const DEFAULT_CLIENT_CONFIG: ClientConfig = { help_enabled: true, help_url: "https://docs.example.com/" };

const BACKEND_VERSION: SystemVersion = { version: "1.4.0", git_sha: "abc1234", build_date: "2026-08-15T09:00:00Z" };

const SERVER_SETTINGS: ServerSettings = {
  accent_color_hex: "#475569",
  logo_band_color_hex: null, logo_band_text_color_hex: null, footer_position: "after_content",
  default_logo_file_id: null,
  default_header_title: "ReqTrack Manager",
  default_login_background_file_id: null,
  email_footer_company_name: null,
  email_footer_website: null,
  email_footer_address: null,
  footer_prefix: null, company_id_label: null, company_id: null,
  org_label_singular: null,
  org_label_plural: null,
  file_uploads_enabled: true,
};

const ORG: Organization = {
  id: "org-1", name: "Acme Corp", created_at: "2026-01-01T00:00:00Z", logo_file_id: null,
  default_template_project_id: null, login_background_file_id: null, slug: "acme", is_active: true,
  disabled_at: null, accent_color_hex: null, logo_band_color_hex: null, logo_band_text_color_hex: null, footer_position: null, report_accent_color_hex: null, report_include_logo: true, header_title: null,
  email_footer_company_name: null, email_footer_website: null, email_footer_address: null,
  code: "ACME", project_code_policy: { kind: "alphanumeric", min_length: 2, max_length: 6, assignment: "auto", locked: false }, enforce_code_everywhere: false,
  force_require_change_request_for_approved_links: false,
  allow_ai_approvals: false,
};

const PROJECT: Project = buildProject({ id: "project-1", organization_id: "org-1" });

/** A group the signed-in person manages, for the Groups I manage entry. */
const MANAGED_GROUP: ManagedGroup = {
  kind: "org_group", id: "group-1", name: "Engineering", organization_id: "org-1", project_id: null, project_name: null,
  synced: false, can_appoint: false, manager_count: 1, members: [], managers: [], access: [],
};

const NO_SERVER_ACCESS: ServerAccess = {
  roles: [], can_view_organizations: false, can_create_organizations: false, can_delete_organizations: false,
  can_manage_entitlements: false, can_administer_server: false,
};
const SERVER_ADMIN_ACCESS: ServerAccess = {
  roles: ["server_admin"], can_view_organizations: true, can_create_organizations: true, can_delete_organizations: true,
  can_manage_entitlements: true, can_administer_server: true,
};

/** Routes every `api.get` call Layout's provider tree can make (branding, terminology, favourites probe,
 * notifications) to fixture data by path prefix; one path-matching mock replaces a spy per story. */
function mockLayoutApis(
  clientConfig: ClientConfig = DEFAULT_CLIENT_CONFIG, enabledModules: ModuleNavEntry[] = [], stagesInUse: boolean | null = true, reviewsDue = 0,
  serverAccess: ServerAccess = NO_SERVER_ACCESS, publishedPolicies: PublicPolicy[] = [], headerTitle = SERVER_SETTINGS.default_header_title,
  projectSettingsAccess: ProjectMemberRoleVisibility | null = null, managedGroups: ManagedGroup[] = [],
  ancestors: Array<{ id: string; name: string }> = [],
) {
  // `useHasReviewsDue` reads one row of the personal reviews-due list; its total decides whether the entry shows.
  spyOn(api, "getPage").mockImplementation(async (path: string): Promise<never> => {
    if (path.startsWith("/api/v1/me/reviews/due")) return { items: [], total: reviewsDue } as never;
    throw new Error(`unmocked page path in Layout story: ${path}`);
  });
  spyOn(api, "get").mockImplementation(async (path: string): Promise<unknown> => {
    if (path === "/api/v1/system/branding") return { ...SERVER_SETTINGS, default_header_title: headerTitle };
    if (path === "/api/v1/orgs") return [ORG];
    // `useHasManagedGroups`: the person's organisations, then the groups they manage in each.
    if (path === "/api/v1/orgs?mine=true") return [ORG];
    if (path === `/api/v1/orgs/${ORG.id}/managed-groups`) return managedGroups;
    if (path === `/api/v1/projects/${PROJECT.id}`) return PROJECT;
    // `ProjectTrail`: the chain above the open project; an empty list draws no trail.
    if (path === `/api/v1/projects/${PROJECT.id}/ancestors`) return ancestors;
    if (path === `/api/v1/orgs/${ORG.id}`) return ORG;
    if (path.startsWith("/api/v1/projects?")) return [] as ProjectListItem[];
    if (path === "/api/v1/notifications") return [];
    if (path === "/api/v1/system/version") return BACKEND_VERSION;
    if (path === "/api/v1/public/policies") return publishedPolicies;
    if (path === "/api/v1/policies/mine") return [];
    if (path === "/api/v1/system/client-config") return clientConfig;
    if (path === "/api/v1/system/access") return serverAccess;
    // `useProjectEnabledModules`: the nav rail calls it on every project route, whether or not a module is
    // registered, so the mock answers it (an unmocked call is an unhandled rejection).
    if (path.endsWith("/enabled-modules")) return enabledModules;
    // `useProjectStageUsage`: decides the Project status entry. Null stands for a person with no role in the project.
    if (path === `/api/v1/projects/${PROJECT.id}/stage-usage`) {
      if (stagesInUse === null) throw new Error("Not a member of this project.");
      return { in_use: stagesInUse };
    }
    // Compliance's `globalNavItems` contribution (`ComplianceGlobalNavLink.tsx`) fetches this for every signed-in
    // user through `Layout.tsx`'s generic module-nav mechanism, and the mock intercepts every `api.get`. `false`
    // leaves the nav-rail assertions unaffected; visibility is covered by `ComplianceGlobalNavLink.stories.tsx`.
    // `useProjectSettingsAccess`: null leaves the read failing, which keeps the settings entry.
    if (path === `/api/v1/projects/${PROJECT.id}/member-role-visibility` && projectSettingsAccess) return projectSettingsAccess;
    if (path === "/api/v1/compliance/nav-visibility") return { visible: false, status_organization_ids: [] };
    throw new Error(`unmocked path in Layout story: ${path}`);
  });
}

const withThemeProvider: Decorator = (Story) => <ThemeProvider>{Story()}</ThemeProvider>;

const meta: Meta<typeof Layout> = {
  title: "Components/Layout",
  component: Layout,
  args: { children: <div>Page content</div> },
  decorators: [withThemeProvider],
};
export default meta;

type Story = StoryObj<typeof Layout>;

export const LoggedOut: Story = {
  decorators: [withAuth(null), withRouter("/login")],
  beforeEach: () => {
    mockLayoutApis();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Page content")).toBeInTheDocument();
    await expect(canvas.queryByRole("navigation")).not.toBeInTheDocument();
  },
};

export const LoggedInNoProject: Story = {
  decorators: [withAuth(buildUser({ display_name: "Alex Morgan", is_server_admin: false })), withRouter("/projects")],
  beforeEach: () => {
    mockLayoutApis();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("navigation")).toBeInTheDocument();
    await expect(canvas.queryByText("Project")).not.toBeInTheDocument();
    await expect(canvas.queryByText("Administration")).not.toBeInTheDocument();
    // The only path to org administration for a non-server-admin.
    await expect(canvas.getByRole("link", { name: "Organisation settings" })).toBeInTheDocument();
    await expect(canvas.queryByRole("link", { name: "My organisations" })).not.toBeInTheDocument();
    // Organisation Files sits directly below Projects in the Global section.
    const links = canvas.getAllByRole("link").map((link) => link.getAttribute("aria-label"));
    await expect(links.indexOf("Files")).toBe(links.indexOf("Projects") + 1);
  },
};

/** The Global section reads Projects, Files, Organisation overview, Organisation resources, Organisation settings; the full
 * Notifications page has no rail entry (the header bell links to it), and with nothing due there is no
 * reviews entry. */
export const GlobalSectionOrderWithNothingDue: Story = {
  decorators: [withAuth(buildUser({ display_name: "Alex Morgan" })), withRouter("/projects")],
  beforeEach: () => {
    mockLayoutApis();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("link", { name: "Organisation settings" });
    // Let the reviews-due read settle, so its absence is a result and not a read still in flight.
    await waitFor(() => expect(api.getPage).toHaveBeenCalled());
    const rail = within(canvas.getByRole("navigation"));
    const names = rail.getAllByRole("link").map((link) => link.getAttribute("aria-label"));
    await expect(names.slice(names.indexOf("Projects"))).toEqual([
      "Projects", "Files", "Organisation overview", "Organisation resources", "Organisation settings",
    ]);
    await expect(rail.queryByRole("link", { name: "My reviews due" })).not.toBeInTheDocument();
    await expect(rail.queryByRole("link", { name: "Notifications" })).not.toBeInTheDocument();
  },
};

/** A review due shows the entry, after Files and before Organisation overview. */
export const ReviewsDueEntryShownWhenSomethingIsDue: Story = {
  decorators: [withAuth(buildUser({ display_name: "Alex Morgan" })), withRouter("/projects")],
  beforeEach: () => {
    mockLayoutApis(DEFAULT_CLIENT_CONFIG, [], true, 2);
  },
  play: async ({ canvasElement }) => {
    const rail = within(within(canvasElement).getByRole("navigation"));
    await rail.findByRole("link", { name: "My reviews due" });
    const names = rail.getAllByRole("link").map((link) => link.getAttribute("aria-label"));
    await expect(names.slice(names.indexOf("Projects"))).toEqual([
      "Projects", "Files", "My reviews due", "Organisation overview", "Organisation resources", "Organisation settings",
    ]);
  },
};

/** Someone who manages a group sees Groups I manage, after My reviews due and before Organisation overview. */
export const GroupsIManageEntryShownToAManager: Story = {
  decorators: [withAuth(buildUser({ display_name: "Alex Morgan" })), withRouter("/projects")],
  beforeEach: () => {
    mockLayoutApis(DEFAULT_CLIENT_CONFIG, [], true, 0, NO_SERVER_ACCESS, [], SERVER_SETTINGS.default_header_title, null, [MANAGED_GROUP]);
  },
  play: async ({ canvasElement }) => {
    const rail = within(within(canvasElement).getByRole("navigation"));
    await rail.findByRole("link", { name: "Groups I manage" });
    const names = rail.getAllByRole("link").map((link) => link.getAttribute("aria-label"));
    await expect(names.slice(names.indexOf("Projects"))).toEqual([
      "Projects", "Files", "Groups I manage", "Organisation overview", "Organisation resources", "Organisation settings",
    ]);
  },
};

/** The Organisation overview and Organisation resources entries each stay active on the page they open. */
export const OrganisationOverviewAndResourcesEntriesAreActiveOnTheirPages: Story = {
  decorators: [withAuth(buildUser({ display_name: "Alex Morgan" })), withRouter("/orgs/org-1/resources/some-section")],
  beforeEach: () => {
    mockLayoutApis();
  },
  play: async ({ canvasElement }) => {
    const rail = within(within(canvasElement).getByRole("navigation"));
    await expect(await rail.findByRole("link", { name: "Organisation resources" })).toHaveClass("active");
    await expect(rail.getByRole("link", { name: "Organisation overview" })).not.toHaveClass("active");
  },
};

/** The organisation Files entry stays active on the page it opens. */
export const OrganisationFilesEntryIsActiveOnItsPage: Story = {
  decorators: [withAuth(buildUser({ display_name: "Alex Morgan" })), withRouter("/orgs/org-1/files")],
  beforeEach: () => {
    mockLayoutApis();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("link", { name: "Files" })).toHaveClass("active");
  },
};

export const LoggedInWithProjectRoute: Story = {
  decorators: [withAuth(buildUser({ display_name: "Alex Morgan" })), withRouter(`/projects/${PROJECT.id}/requirements`)],
  beforeEach: () => {
    mockLayoutApis();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Project")).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: "Requirements" })).toHaveClass("active");
  },
};

export const ServerAdmin: Story = {
  decorators: [withAuth(buildUser({ display_name: "Sam Admin", is_server_admin: true })), withRouter("/projects")],
  beforeEach: () => {
    mockLayoutApis(DEFAULT_CLIENT_CONFIG, [], true, 0, SERVER_ADMIN_ACCESS);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Administration")).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: /Server management/ })).toBeInTheDocument();
  },
};

/** A Platform subscription manager sees Organisations and Server management (Modules only). */
export const PlatformSubscriptionManager: Story = {
  decorators: [withAuth(buildUser({ display_name: "Pat Manager", is_server_admin: false })), withRouter("/projects")],
  beforeEach: () => {
    mockLayoutApis(DEFAULT_CLIENT_CONFIG, [], true, 0, {
      roles: ["subscription_manager"], can_view_organizations: true, can_create_organizations: true,
      can_delete_organizations: false, can_manage_entitlements: true, can_administer_server: false,
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Administration")).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: "Organisations" })).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: /Server management/ })).toBeInTheDocument();
  },
};

/** A Subscription removal authority sees only Organisations, never Server management. */
export const SubscriptionRemovalAuthority: Story = {
  decorators: [withAuth(buildUser({ display_name: "Robin Remover", is_server_admin: false })), withRouter("/projects")],
  beforeEach: () => {
    mockLayoutApis(DEFAULT_CLIENT_CONFIG, [], true, 0, {
      roles: ["subscription_removal_authority"], can_view_organizations: true, can_create_organizations: false,
      can_delete_organizations: true, can_manage_entitlements: false, can_administer_server: false,
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Administration")).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: "Organisations" })).toBeInTheDocument();
    await expect(canvas.queryByRole("link", { name: /Server management/ })).not.toBeInTheDocument();
  },
};

/** The page footer's build identity: the frontend's build constants (unset in a Storybook build, so `version.ts`'s
 * "dev"/"unknown" fallback applies) plus the backend's from `GET /api/v1/system/version`, rendered once it
 * resolves. The footer does not depend on the navigation rail's state. */
export const ShowsVersionFooter: Story = {
  decorators: [withAuth(buildUser({ display_name: "Alex Morgan", is_server_admin: false })), withRouter("/projects")],
  beforeEach: () => {
    mockLayoutApis();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Version: vdev/v1.4.0")).toBeInTheDocument();
    await expect(canvas.getByRole("contentinfo", { name: "Page footer" })).toBeInTheDocument();
  },
};

/** The policies link is in the page footer, so a narrow viewport (the rail forced to icons) still shows it. */
export const PoliciesLinkSurvivesACollapsedRail: Story = {
  decorators: [withAuth(buildUser({ display_name: "Alex Morgan" })), withRouter("/projects")],
  beforeEach: () => {
    mockLayoutApis(DEFAULT_CLIENT_CONFIG, [], true, 0, NO_SERVER_ACCESS, [buildPublicPolicy()]);
  },
  play: async ({ canvasElement }) => {
    await page.viewport(700, 800);
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("navigation")).toHaveClass("nav-rail-icons"));
    const footer = canvas.getByRole("contentinfo", { name: "Page footer" });
    await expect(await within(footer).findByRole("link", { name: "Policies" })).toHaveAttribute("href", "/policies");
  },
};

/** The header Help icon is an external link to the operator-configured URL
 * (`HELP_URL`), opening in a new tab. */
export const HelpLinkOpensConfiguredUrl: Story = {
  decorators: [withAuth(buildUser({ display_name: "Alex Morgan", is_server_admin: false })), withRouter("/projects")],
  beforeEach: () => {
    mockLayoutApis();
  },
  play: async ({ canvasElement }) => {
    const link = await within(canvasElement).findByRole("link", { name: "Help (opens in a new tab)" });
    await expect(link).toHaveAttribute("href", "https://docs.example.com/");
    await expect(link).toHaveAttribute("target", "_blank");
    await expect(link).toHaveAttribute("rel", "noopener noreferrer");
  },
};

/** `HELP_ENABLED=false` removes the Help icon entirely. */
export const HelpLinkHiddenWhenDisabled: Story = {
  decorators: [withAuth(buildUser({ display_name: "Alex Morgan", is_server_admin: false })), withRouter("/projects")],
  beforeEach: () => {
    mockLayoutApis({ help_enabled: false, help_url: "https://docs.example.com/" });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByText("Version: vdev/v1.4.0");
    await expect(canvas.queryByRole("link", { name: /^Help/ })).not.toBeInTheDocument();
  },
};

/** A nested project's trail is drawn once, above the page content, for any project address; a top-level project has none. */
export const NestedProjectShowsTheTrailAboveThePage: Story = {
  decorators: [withAuth(buildUser({ display_name: "Alex Morgan" })), withRouter("/projects/project-1/requirements")],
  beforeEach: () => {
    mockLayoutApis(DEFAULT_CLIENT_CONFIG, [], true, 0, NO_SERVER_ACCESS, [], SERVER_SETTINGS.default_header_title, null, [], [{ id: "parent-1", name: "Solstice Programme" }]);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const trail = await canvas.findByRole("navigation", { name: "Project trail" });
    await expect(within(trail).getByRole("link", { name: "Solstice Programme" })).toHaveAttribute("href", "/projects/parent-1");
    await expect(canvas.getAllByRole("navigation", { name: "Project trail" })).toHaveLength(1);
    // Above the page content, not below it.
    const content = canvas.getByText("Page content");
    await expect(trail.compareDocumentPosition(content) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  },
};

export const TopLevelProjectHasNoTrail: Story = {
  decorators: [withAuth(buildUser({ display_name: "Alex Morgan" })), withRouter("/projects/project-1/requirements")],
  beforeEach: () => {
    mockLayoutApis();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(api.get).toHaveBeenCalledWith(`/api/v1/projects/${PROJECT.id}/ancestors`));
    await expect(canvas.queryByRole("navigation", { name: "Project trail" })).not.toBeInTheDocument();
  },
};

/** Pins the collapse/expand toggle's tooltip position: the toggle is `position: fixed` with a `left` CSS var that
 * changes with collapse state, so `Tooltip`'s in-flow wrapper would size to zero and land away from the button.
 * The wrapper gets the button's fixed placement (`Tooltip`'s `className`/`style`); this asserts the bubble is
 * centred on the button's real on-screen box, not a hard-coded pixel value. */
export const ToggleTooltipTracksButtonPosition: Story = {
  decorators: [withAuth(buildUser({ display_name: "Alex Morgan" })), withRouter("/projects")],
  beforeEach: () => {
    mockLayoutApis();
  },
  play: async ({ canvasElement }) => {
    await page.viewport(1280, 800);
    const canvas = within(canvasElement);
    const toggle = await waitFor(() => canvas.getByRole("button", { name: "Collapse navigation" }));
    await userEvent.hover(toggle);
    // Several other rail/header controls also render their own (hidden)
    // tooltip bubbles, so this must match by name, not just role.
    const bubble = await waitFor(() =>
      within(document.body).getByRole("tooltip", { name: "Collapse navigation", hidden: true })
    );
    await waitFor(() => expect(bubble).toHaveStyle({ opacity: "1" }));
    const buttonRect = toggle.getBoundingClientRect();
    const bubbleRect = bubble.getBoundingClientRect();
    const buttonCenterX = buttonRect.left + buttonRect.width / 2;
    const bubbleCenterX = bubbleRect.left + bubbleRect.width / 2;
    await expect(Math.abs(bubbleCenterX - buttonCenterX)).toBeLessThan(2);
  },
};

/** Pins that below theme.css's 860px nav-rail breakpoint, where CSS force-collapses the rail to icons regardless
 * of the `nav_rail_collapsed` preference, every link still has a tooltip (`Layout.tsx`'s `railIconOnly`:
 * preference OR `useNarrowViewport`). */
export const NarrowViewportShowsLinkTooltips: Story = {
  decorators: [withAuth(buildUser({ display_name: "Alex Morgan" })), withRouter(`/projects/${PROJECT.id}/requirements`)],
  beforeEach: () => {
    mockLayoutApis();
  },
  play: async ({ canvasElement }) => {
    await page.viewport(700, 800);
    const canvas = within(canvasElement);
    // The `matchMedia` "change" listener behind `useNarrowViewport` fires asynchronously relative to
    // `page.viewport()` (see FilterPanel.stories.tsx): wait for the rail to reflect icon-only mode.
    await waitFor(() => expect(canvas.getByRole("navigation")).toHaveClass("nav-rail-icons"));
    const link = canvas.getByRole("link", { name: "Requirements" });
    await userEvent.hover(link);
    // Several other rail/header controls also render their own (hidden)
    // tooltip bubbles, so this must match by name, not just role.
    const bubble = await waitFor(() =>
      within(document.body).getByRole("tooltip", { name: "Requirements", hidden: true })
    );
    await waitFor(() => expect(bubble).toHaveStyle({ opacity: "1" }));
  },
};

/** A module with five nav entries, one per sub-component, as Context & Strategy declares them. */
function subComponentModule(disabled: string[]): ModuleNavEntry {
  const entry = (nav_label: string, path: string, sub_component: string) => ({
    nav_label, nav_path: `/projects/${PROJECT.id}/modules/demo/${path}`, nav_icon: "puzzle", sub_component,
  });
  return {
    module_key: "demo", name: "Demo module", disabled_sub_components: disabled,
    frontend_manifest: {
      tier: "installed", nav_label: "Alpha", nav_path: `/projects/${PROJECT.id}/modules/demo/alpha`, nav_icon: "puzzle",
      nav_sub_component: "alpha", frame_url: null, remote_entry_url: null, exposed_module: null,
      additional_nav_entries: [entry("Beta", "beta", "beta"), entry("Gamma", "gamma", "gamma")],
    },
  };
}

/** An entry whose sub-component is off for the project is not in the rail, and History and Project admin
 * come last, after the module's entries. */
export const HidesNavEntriesOfDisabledSubComponents: Story = {
  decorators: [withAuth(buildUser({ display_name: "Alex Morgan" })), withRouter(`/projects/${PROJECT.id}/requirements`)],
  beforeEach: () => {
    mockLayoutApis(DEFAULT_CLIENT_CONFIG, [subComponentModule(["beta"])]);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("link", { name: "Alpha" });
    await expect(canvas.getByRole("link", { name: "Gamma" })).toBeInTheDocument();
    await expect(canvas.queryByRole("link", { name: "Beta" })).not.toBeInTheDocument();
    const names = canvas.getAllByRole("link").map((link) => link.getAttribute("aria-label") ?? link.textContent);
    const order = ["Requirements due for review", "Alpha", "Gamma", "Project history", "Project admin"].map((name) => names.indexOf(name));
    await expect(order.every((index) => index >= 0)).toBe(true);
    await expect(order).toEqual([...order].sort((a, b) => a - b));
  },
};

/** The settings entry is for someone who manages the project or may read its members' roles; a viewer with neither does not see it. */
export const LeavesOutProjectAdminForAViewerWhoCannotSeeRoles: Story = {
  decorators: [withAuth(buildUser({ display_name: "Alex Morgan" })), withRouter(`/projects/${PROJECT.id}/requirements`)],
  beforeEach: () => {
    mockLayoutApis(
      DEFAULT_CLIENT_CONFIG, [], true, 0, NO_SERVER_ACCESS, [], SERVER_SETTINGS.default_header_title,
      buildProjectVisibility({ can_manage: false, can_see_roles: false }),
    );
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("link", { name: "Project history" });
    await waitFor(() => expect(canvas.queryByRole("link", { name: "Project admin" })).not.toBeInTheDocument());
  },
};

/** A viewer who may read the members' roles keeps the entry. */
export const KeepsProjectAdminForAViewerWhoSeesRoles: Story = {
  decorators: [withAuth(buildUser({ display_name: "Alex Morgan" })), withRouter(`/projects/${PROJECT.id}/requirements`)],
  beforeEach: () => {
    mockLayoutApis(
      DEFAULT_CLIENT_CONFIG, [], true, 0, NO_SERVER_ACCESS, [], SERVER_SETTINGS.default_header_title,
      buildProjectVisibility({ can_manage: false, can_see_roles: true }),
    );
  },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByRole("link", { name: "Project admin" })).toBeInTheDocument();
  },
};

/** The primary entry hides by the same rule. */
export const HidesPrimaryNavEntryOfDisabledSubComponent: Story = {
  ...HidesNavEntriesOfDisabledSubComponents,
  beforeEach: () => {
    mockLayoutApis(DEFAULT_CLIENT_CONFIG, [subComponentModule(["alpha"])]);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("link", { name: "Beta" });
    await expect(canvas.queryByRole("link", { name: "Alpha" })).not.toBeInTheDocument();
  },
};

/** Members of a page group are one rail entry named for the group; it opens the first member and stays active on every member's page. */
export const FoldsAPageGroupIntoOneRailEntry: Story = {
  decorators: [withAuth(buildUser({ display_name: "Alex Morgan" })), withRouter(`/projects/${PROJECT.id}/modules/context_strategy/guiding-principles`)],
  beforeEach: () => {
    mockLayoutApis(DEFAULT_CLIENT_CONFIG, groupedModules(PROJECT.id));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const strategy = await canvas.findByRole("link", { name: "Strategy" });
    await expect(strategy).toHaveAttribute("href", `/projects/${PROJECT.id}/modules/context_strategy/strategies`);
    await expect(strategy).toHaveClass("active");
    await expect(canvas.getByRole("link", { name: "Decisions" })).toHaveAttribute("href", `/projects/${PROJECT.id}/modules/decisions`);
    await expect(canvas.getByRole("link", { name: "Decisions" })).not.toHaveClass("active");
    await expect(canvas.getByRole("link", { name: "Pain points" })).toBeInTheDocument();
    for (const member of ["Strategies", "Guiding principles", "Open questions"]) {
      await expect(canvas.queryByRole("link", { name: member })).not.toBeInTheDocument();
    }
  },
};

/** A group with one member in effect is that member's own entry under its own name. */
export const ShowsALoneGroupMemberUnderItsOwnName: Story = {
  ...FoldsAPageGroupIntoOneRailEntry,
  beforeEach: () => {
    mockLayoutApis(DEFAULT_CLIENT_CONFIG, groupedModules(PROJECT.id, ["strategy"], false));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("link", { name: "Guiding principles" });
    await expect(canvas.getByRole("link", { name: "Open questions" })).toBeInTheDocument();
    await expect(canvas.queryByRole("link", { name: "Strategy" })).not.toBeInTheDocument();
  },
};

/** One page serving several sub-components (`nav_sub_components_any`), as the People page does. */
function anyOfModule(disabled: string[]): ModuleNavEntry {
  return {
    module_key: "demo", name: "Demo module", disabled_sub_components: disabled,
    frontend_manifest: {
      tier: "installed", nav_label: "People", nav_path: `/projects/${PROJECT.id}/modules/demo/people`, nav_icon: "users",
      nav_sub_components_any: ["alpha", "beta", "gamma"], frame_url: null, remote_entry_url: null, exposed_module: null,
      additional_nav_entries: [],
    },
  };
}

/** A combined entry stays while any one of the sub-components it serves is on. */
export const KeepsCombinedNavEntryWhileAnySubComponentIsOn: Story = {
  ...HidesNavEntriesOfDisabledSubComponents,
  beforeEach: () => {
    mockLayoutApis(DEFAULT_CLIENT_CONFIG, [anyOfModule(["alpha", "beta"])]);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("link", { name: "People" })).toBeInTheDocument();
  },
};

/** ...and goes only when every one of them is off. */
export const HidesCombinedNavEntryWhenAllSubComponentsAreOff: Story = {
  ...HidesNavEntriesOfDisabledSubComponents,
  beforeEach: () => {
    mockLayoutApis(DEFAULT_CLIENT_CONFIG, [anyOfModule(["alpha", "beta", "gamma"])]);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("link", { name: "Project history" });
    await expect(canvas.queryByRole("link", { name: "People" })).not.toBeInTheDocument();
  },
};

/** 40 modules' worth of entries: the item list scrolls inside the rail, below the collapse toggle, so the
 * scrollbar and the toggle never overlap (the collapsed rail is covered by the Playwright spec). */
function longRailModules(): ModuleNavEntry[] {
  return Array.from({ length: 40 }, (_, i) => ({
    module_key: `m${i}`, name: `Module ${i}`,
    frontend_manifest: {
      tier: "installed" as const, nav_label: `Module entry ${i}`, nav_path: `/projects/${PROJECT.id}/modules/m${i}/x`,
      nav_icon: "puzzle", frame_url: null, remote_entry_url: null, exposed_module: null,
    },
  }));
}

export const LongRailScrollbarClearsToggle: Story = {
  decorators: [withAuth(buildUser({ display_name: "Alex Morgan" })), withRouter(`/projects/${PROJECT.id}/requirements`)],
  beforeEach: () => {
    mockLayoutApis(DEFAULT_CLIENT_CONFIG, longRailModules());
  },
  play: async ({ canvasElement }) => {
    await page.viewport(1280, 700);
    const canvas = within(canvasElement);
    await canvas.findByRole("link", { name: "Module entry 39" });
    const scroll = canvasElement.querySelector<HTMLElement>(".nav-rail-scroll")!;
    await expect(scroll.scrollHeight).toBeGreaterThan(scroll.clientHeight);
    const rail = canvasElement.querySelector<HTMLElement>(".nav-rail")!;
    await expect(getComputedStyle(rail).overflowY).not.toBe("auto");
    const toggle = canvas.getByRole("button", { name: "Collapse navigation" });
    // The list starts at the top of the rail, level with the toggle, and leaves the strip under the toggle free
    // so neither a link nor the scrollbar runs under it.
    const t = toggle.getBoundingClientRect();
    await expect(scroll.getBoundingClientRect().top).toBeLessThanOrEqual(canvasElement.querySelector(".nav-rail")!.getBoundingClientRect().top + 1);
    await expect(scroll.getBoundingClientRect().right).toBeLessThanOrEqual(t.left + 1);
    // The first item (a section label or a link) is level with the toggle, not below it.
    const first = (scroll.firstElementChild as HTMLElement).getBoundingClientRect();
    await expect(first.top).toBeGreaterThanOrEqual(t.top - 1);
    await expect(first.top).toBeLessThanOrEqual(t.bottom);
    for (const link of canvasElement.querySelectorAll<HTMLElement>(".nav-rail-scroll a")) {
      const r = link.getBoundingClientRect();
      const overlaps = r.left < t.right && r.right > t.left && r.top < t.bottom && r.bottom > t.top;
      await expect(overlaps).toBe(false);
    }
  },
};

export const LongRailLight: Story = { ...LongRailScrollbarClearsToggle, globals: { theme: "light" } };
export const LongRailDark: Story = { ...LongRailScrollbarClearsToggle, globals: { theme: "dark" } };

export const LightTheme: Story = { ...LoggedInWithProjectRoute, globals: { theme: "light" } };
export const DarkTheme: Story = { ...LoggedInWithProjectRoute, globals: { theme: "dark" } };

/** The governance module as the enabled-modules read lists it, with the sub-components that are off. */
const governanceModule = (off: string[] = []): ModuleNavEntry[] => [
  { module_key: "traceability", name: "Traceability & Governance", frontend_manifest: null, disabled_sub_components: off },
];

/** One story of the Project status entry for a given use of stages and set of enabled modules. */
const projectStatusStory = (stagesInUse: boolean | null, modules: ModuleNavEntry[], play: Story["play"]): Story => ({
  decorators: [withAuth(buildUser({ display_name: "Alex Morgan" })), withRouter(`/projects/${PROJECT.id}/requirements`)],
  beforeEach: () => {
    mockLayoutApis(DEFAULT_CLIENT_CONFIG, modules, stagesInUse);
  },
  play,
});

/** The Project status entry is absent. */
const expectNoProjectStatus: Story["play"] = async ({ canvasElement }) => {
  const canvas = within(canvasElement);
  await canvas.findByRole("link", { name: "Project history" });
  await waitFor(() => expect(canvas.queryByRole("link", { name: "Project status" })).not.toBeInTheDocument());
};

/** Hovers the Project status entry and returns its tooltip's text. */
async function projectStatusHelp(canvasElement: HTMLElement): Promise<string> {
  await userEvent.hover(await within(canvasElement).findByRole("link", { name: "Project status" }));
  return (await within(document.body).findByRole("tooltip")).textContent ?? "";
}

/** The Project status entry is in the project rail once the project uses its stages, and says what the page holds. */
export const ShowsProjectStatusOnceStagesAreUsed: Story = projectStatusStory(true, [], async ({ canvasElement }) => {
  await expect(await projectStatusHelp(canvasElement)).toBe("Each stage's current status, progress and expected dates.");
});

/** A project still on its default stage, with no module tab, is not offered the entry. */
export const HidesProjectStatusUntilStagesAreUsed: Story = projectStatusStory(false, [], expectNoProjectStatus);

/** Governance health puts the entry in the rail before the stages are used, and the tooltip names both tabs. */
export const GovernanceHealthShowsProjectStatus: Story = projectStatusStory(false, governanceModule(), async ({ canvasElement }) => {
  const help = await projectStatusHelp(canvasElement);
  await expect(help).toContain("Stages: Each stage's current status, progress and expected dates.");
  await expect(help).toContain("Governance health: Progress per record type, reviews due and baseline check results.");
});

/** With the Governance health part off and the stages unused there is nothing to open. */
export const GovernanceHealthOffHidesProjectStatus: Story = projectStatusStory(false, governanceModule(["governance_health"]), expectNoProjectStatus);

/** A person with no role in the project is not offered the page, whatever modules are on. */
export const NoRoleInTheProjectHidesProjectStatus: Story = projectStatusStory(null, governanceModule(), expectNoProjectStatus);

const FOLDED_GLOBAL = { "nav_group_folded:global": true };

/** A group label folds and unfolds its entries; the other groups are not affected. */
export const GroupFoldsAndUnfolds: Story = {
  decorators: [withStatefulAuth(buildUser({ display_name: "Alex Morgan" })), withRouter(`/projects/${PROJECT.id}/requirements`)],
  beforeEach: () => {
    mockLayoutApis();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const global = await canvas.findByRole("button", { name: "Global" });
    await expect(global).toHaveAttribute("aria-expanded", "true");
    await expect(canvas.getByRole("link", { name: "Organisation settings" })).toBeVisible();
    await userEvent.click(global);
    await expect(global).toHaveAttribute("aria-expanded", "false");
    await expect(canvas.queryByRole("link", { name: "Organisation settings" })).not.toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: "Requirements" })).toBeVisible();
    await userEvent.click(global);
    await expect(canvas.getByRole("link", { name: "Organisation settings" })).toBeVisible();
  },
};

/** A folded group stays folded on load while the page is elsewhere. */
export const GroupStartsFoldedWhenStoredFolded: Story = {
  decorators: [withStatefulAuth(buildUser({ ui_preferences: FOLDED_GLOBAL })), withRouter(`/projects/${PROJECT.id}/requirements`)],
  beforeEach: () => {
    mockLayoutApis();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("link", { name: "Requirements" });
    await expect(canvas.getByRole("button", { name: "Global" })).toHaveAttribute("aria-expanded", "false");
    await expect(canvas.queryByRole("link", { name: "Organisation settings" })).not.toBeInTheDocument();
  },
};

/** Opening a page inside a folded group unfolds it, so the current entry is visible on arrival. */
export const ArrivingInAFoldedGroupUnfoldsIt: Story = {
  decorators: [withStatefulAuth(buildUser({ ui_preferences: FOLDED_GLOBAL })), withRouter("/projects")],
  beforeEach: () => {
    mockLayoutApis();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("button", { name: "Global" })).toHaveAttribute("aria-expanded", "true"));
    await expect(canvas.getByRole("link", { name: "Projects" })).toHaveClass("active");
    await expect(canvas.getByRole("link", { name: "Organisation settings" })).toBeVisible();
  },
};

/** Folding the group that holds the current page leaves only that entry. */
export const FoldingTheActiveGroupKeepsTheActiveEntry: Story = {
  decorators: [withStatefulAuth(buildUser()), withRouter("/projects")],
  beforeEach: () => {
    mockLayoutApis();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const global = await canvas.findByRole("button", { name: "Global" });
    await userEvent.click(global);
    await expect(global).toHaveAttribute("aria-expanded", "false");
    await expect(canvas.getByRole("link", { name: "Projects" })).toBeVisible();
    await expect(canvas.queryByRole("link", { name: "Organisation settings" })).not.toBeInTheDocument();
    // Still folded after the arrival rule has run: the person's own fold is not undone on the same page.
    await new Promise((resolve) => setTimeout(resolve, 100));
    await expect(global).toHaveAttribute("aria-expanded", "false");
  },
};

/** The icon-only rail has no group buttons and shows every entry, whatever was folded. */
export const IconOnlyRailShowsNoGroupToggles: Story = {
  decorators: [
    withStatefulAuth(buildUser({ ui_preferences: { ...FOLDED_GLOBAL, nav_rail_collapsed: true } })),
    withRouter(`/projects/${PROJECT.id}/requirements`),
  ],
  beforeEach: () => {
    mockLayoutApis();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("link", { name: "Requirements" });
    await expect(canvas.queryByRole("button", { name: "Global" })).not.toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: "Organisation settings" })).toBeVisible();
  },
};

/** The navigation collapse toggle is a circle in both states of the rail (square box, 50% radius). */
export const NavigationToggleIsACircle: Story = {
  decorators: [withStatefulAuth(buildUser({ display_name: "Alex Morgan" })), withRouter("/projects")],
  beforeEach: () => {
    mockLayoutApis();
  },
  play: async ({ canvasElement }) => {
    await page.viewport(1280, 800);
    const canvas = within(canvasElement);
    for (const name of ["Collapse navigation", "Expand navigation"]) {
      const toggle = await canvas.findByRole("button", { name });
      const box = toggle.getBoundingClientRect();
      await expect(box.width).toBe(box.height);
      await expect(getComputedStyle(toggle).borderTopLeftRadius).toBe("50%");
      await expect(roundButtonViolations(canvasElement)).toEqual([]);
      await userEvent.click(toggle);
    }
  },
};

export const NavigationToggleIsACircleDark: Story = { ...NavigationToggleIsACircle, globals: { theme: "dark" } };

/** The header's controls that stick out of the bar or past the window's edge. */
function controlsOutsideHeader(root: HTMLElement): string[] {
  const header = root.querySelector<HTMLElement>("header.app-header")!;
  const bar = header.getBoundingClientRect();
  return [...header.querySelectorAll<HTMLElement>("a, button, input")]
    .filter((control) => control.offsetParent !== null)
    .filter((control) => {
      const box = control.getBoundingClientRect();
      return box.top < bar.top - 0.5 || box.bottom > bar.bottom + 0.5 || box.left < -0.5 || box.right > window.innerWidth + 0.5;
    })
    .map((control) => control.getAttribute("aria-label") ?? control.textContent ?? control.tagName);
}

/** With a long organisation title and a long name, every header control stays inside the bar at phone, tablet and desktop
 * widths; on a phone the account link is an icon that keeps the person's name as its accessible name. */
export const HeaderFitsNarrowScreens: Story = {
  decorators: [
    withAuth(buildUser({ display_name: "Alexandra Montgomery-Featherstonehaugh of the Programme Office" })),
    withRouter("/projects"),
  ],
  beforeEach: () => {
    mockLayoutApis(DEFAULT_CLIENT_CONFIG, [], true, 0, NO_SERVER_ACCESS, [], "Solstice Robotics Requirements and Compliance Register");
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByText("Solstice Robotics Requirements and Compliance Register");
    for (const width of [320, 390, 700, 1280]) {
      await page.viewport(width, 800);
      await waitFor(() => expect(controlsOutsideHeader(canvasElement)).toEqual([]));
      await expect(canvas.getByRole("link", { name: /Programme Office — Preferences/ })).toBeVisible();
    }
  },
};

/** The header's search, notifications, help and Sign out controls have no outline at rest, and the
 * rail's collapse toggle is a filled disc with a shadow instead of an outline (style guide "Pattern: button chrome"). */
export const HeaderControlsAreQuiet: Story = {
  decorators: [withStatefulAuth(buildUser({ display_name: "Alex Morgan" })), withRouter("/projects")],
  beforeEach: () => {
    mockLayoutApis();
  },
  play: async ({ canvasElement }) => {
    await page.viewport(1280, 800);
    const canvas = within(canvasElement);
    await canvas.findByRole("button", { name: "Sign out" });
    for (const name of ["Sign out", "Notifications", "Help (opens in a new tab)", "Search"]) {
      const control = canvas.getByRole(name === "Help (opens in a new tab)" ? "link" : "button", { name });
      const style = getComputedStyle(control);
      await expect(style.borderTopColor).toBe("rgba(0, 0, 0, 0)");
      await expect(style.backgroundColor).toBe("rgba(0, 0, 0, 0)");
    }
    const toggle = canvas.getByRole("button", { name: "Collapse navigation" });
    await expect(getComputedStyle(toggle).borderTopColor).toBe("rgba(0, 0, 0, 0)");
    await expect(getComputedStyle(toggle).boxShadow).not.toBe("none");
    await expect(buttonChromeViolations(canvasElement)).toEqual([]);
  },
};

export const HeaderControlsAreQuietDark: Story = { ...HeaderControlsAreQuiet, globals: { theme: "dark" } };

/** On a phone the account link is a bare icon: no outline, the same tint on hover. */
export const HeaderControlsAreQuietOnAPhone: Story = {
  ...HeaderControlsAreQuiet,
  play: async ({ canvasElement }) => {
    await page.viewport(390, 800);
    const canvas = within(canvasElement);
    const account = await canvas.findByRole("link", { name: /Alex Morgan — Preferences/ });
    await expect(getComputedStyle(account).borderTopWidth).toBe("0px");
    await expect(buttonChromeViolations(canvasElement)).toEqual([]);
  },
};
