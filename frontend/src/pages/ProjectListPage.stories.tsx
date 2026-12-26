import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../api/client";
import type { Organization } from "../api/types";
import { buildProjectListItem, buildUnjoinedProjectListItem, buildUser, withRouter, withStatefulAuth, withToast } from "../testing/storybook-helpers";
import { requiredCaptions } from "../testing/requiredMarkers";
import { ProjectListPage } from "./ProjectListPage";

function org(overrides: Partial<Organization>): Organization {
  return {
    id: "org-1", name: "Acme Corp", created_at: "2026-01-01T00:00:00Z", logo_file_id: null,
    default_template_project_id: null, login_background_file_id: null, slug: "acme", is_active: true,
    disabled_at: null, accent_color_hex: null, logo_band_color_hex: null, logo_band_text_color_hex: null, footer_position: null, report_accent_color_hex: null, report_include_logo: true, header_title: null,
    email_footer_company_name: null, email_footer_website: null, email_footer_address: null,
  code: "ACME", project_code_policy: { kind: "alphanumeric", min_length: 2, max_length: 6, assignment: "auto", locked: false }, enforce_code_everywhere: false,
  force_require_change_request_for_approved_links: false,
  allow_ai_approvals: false,
    ...overrides,
  };
}

const singleOrgProjects = [
  buildProjectListItem({ id: "p1", name: "Atlas Platform", organization_id: "org-1", organization_name: "Acme Corp" }),
  buildProjectListItem({ id: "p2", name: "Beacon Mobile", organization_id: "org-1", organization_name: "Acme Corp", is_favorite: true }),
];

const MODULE_OPTIONS = [
  { value: "traceability", label: "Traceability & Governance" },
  { value: "traceability:traceability_matrices", label: "Traceability & Governance: Traceability matrices" },
];

function mockProjectListApis(opts: { orgs: Organization[]; projects: ReturnType<typeof buildProjectListItem>[] }) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/module-filter-options")) return MODULE_OPTIONS;
    if (path.includes("/orgs?mine=true")) return opts.orgs;
    // The template picker reads its own list; the default list leaves templates out.
    if (path.includes("templates_only=true")) return opts.projects.filter((p) => p.is_template);
    return opts.projects.filter((p) => !p.is_template);
  });
  spyOn(api, "getPage").mockImplementation(async (path: string) => {
    const items = path.includes("include_templates=true") ? opts.projects : opts.projects.filter((p) => !p.is_template);
    return { items, total: items.length };
  });
}

const meta: Meta<typeof ProjectListPage> = {
  title: "Pages/ProjectListPage",
  component: ProjectListPage,
  decorators: [withStatefulAuth(buildUser({ is_server_admin: false })), withRouter("/projects"), withToast()],
};
export default meta;

type Story = StoryObj<typeof ProjectListPage>;

export const SingleOrgTilesView: Story = {
  beforeEach: () => mockProjectListApis({ orgs: [org({})], projects: singleOrgProjects }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    // A single org: the org filter dropdown and per-card org name are both hidden.
    await expect(canvas.queryByText("Acme Corp")).not.toBeInTheDocument();
  },
};

export const MultipleOrgsShowOrgColumnAndFilter: Story = {
  beforeEach: () =>
    mockProjectListApis({
      orgs: [org({ id: "org-1", name: "Acme Corp" }), org({ id: "org-2", name: "Beta Inc" })],
      projects: singleOrgProjects,
    }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getAllByText("Acme Corp").length).toBeGreaterThan(0));
    await expect(canvas.getByText("All organisations")).toBeInTheDocument();
  },
};

export const ListView: Story = {
  beforeEach: () => mockProjectListApis({ orgs: [org({})], projects: singleOrgProjects }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "List view" }));
    await expect(canvas.getByRole("columnheader", { name: "Name" })).toBeInTheDocument();
  },
};

// Hierarchical projects (docs/decisions.md).
const hierarchyProjects = [
  buildProjectListItem({
    id: "parent1", name: "Platform", organization_id: "org-1", organization_name: "Acme Corp",
    children: [{ id: "child1", name: "Authentication" }],
  }),
  buildProjectListItem({
    id: "child1", name: "Authentication", organization_id: "org-1", organization_name: "Acme Corp",
    parent_project_id: "parent1", parent_project_name: "Platform",
  }),
];

function mockProjectListApisWithTree(opts: {
  orgs: Organization[];
  projects: ReturnType<typeof buildProjectListItem>[];
  treeNodes?: unknown[];
}) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/module-filter-options")) return [];
    if (path.includes("/orgs?mine=true")) return opts.orgs;
    if (path.startsWith("/api/v1/projects/tree")) return opts.treeNodes ?? [];
    if (path.startsWith("/api/v1/projects?archived=false") && !path.includes("limit")) return opts.projects;
    return opts.projects;
  });
  spyOn(api, "getPage").mockResolvedValue({ items: opts.projects, total: opts.projects.length });
}

export const HierarchyLabelsOnTileView: Story = {
  beforeEach: () => mockProjectListApisWithTree({ orgs: [org({})], projects: hierarchyProjects }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    // "Platform" appears twice (its tile heading and "Child of: Platform" on the child's tile), so assert on the "Child of:"/"Parent of:" label text.
    await waitFor(() => expect(canvas.getByText("Child of:")).toBeInTheDocument());
    await expect(canvas.getByText("Parent of:")).toBeInTheDocument();
  },
};

export const HierarchyLabelsOnListView: Story = {
  beforeEach: () => mockProjectListApisWithTree({ orgs: [org({})], projects: hierarchyProjects }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getAllByText("Platform").length).toBeGreaterThan(0));
    await userEvent.click(canvas.getByRole("button", { name: "List view" }));
    await expect(canvas.getByText("Child of:")).toBeInTheDocument();
  },
};

/** With no hierarchy in the accessible set the tree toggle button is not rendered (`showTreeOption`), not merely disabled. */
export const TreeToggleHiddenWithoutHierarchy: Story = {
  beforeEach: () => mockProjectListApisWithTree({ orgs: [org({})], projects: singleOrgProjects }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await expect(canvas.queryByRole("button", { name: "Tree view" })).not.toBeInTheDocument();
  },
};

export const TreeViewRendersHierarchy: Story = {
  beforeEach: () =>
    mockProjectListApisWithTree({
      orgs: [org({})],
      projects: hierarchyProjects,
      treeNodes: [
        {
          id: "parent1", name: "Platform", organization_id: "org-1", is_archived: false,
          children: [{ id: "child1", name: "Authentication", organization_id: "org-1", is_archived: false, children: [] }],
        },
      ],
    }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("button", { name: "Tree view" })).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "Tree view" }));
    await waitFor(() => expect(canvas.getAllByRole("link", { name: "Platform" }).length).toBeGreaterThan(0));
    await expect(canvas.getByRole("link", { name: "Authentication" })).toBeInTheDocument();
  },
};

/** The favourites-only `FilterCheckbox` sends `favorite_only=true` on `GET /projects`, the parameter `FavouritesPage.tsx` uses. */
export const FavouritesOnlyFilterNarrowsTheList: Story = {
  beforeEach: () => mockProjectListApis({ orgs: [org({})], projects: singleOrgProjects }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("checkbox", { name: "Favourites only" }));
    await waitFor(() =>
      expect(api.getPage).toHaveBeenLastCalledWith(expect.stringContaining("favorite_only=true"))
    );
  },
};

/** `Pattern: role display`: a user holding `project_manager` and a lower tier on one project (possible through different group
 * memberships) sees only "Project manager", not every role held. */
export const RoleBadgesCollapseToTheEffectiveHighest: Story = {
  beforeEach: () =>
    mockProjectListApis({
      orgs: [org({})],
      projects: [
        buildProjectListItem({
          id: "p1", name: "Atlas Platform", organization_id: "org-1", organization_name: "Acme Corp",
          my_roles: ["project_manager", "stakeholder"],
        }),
        buildProjectListItem({
          id: "p2", name: "Beacon Mobile", organization_id: "org-1", organization_name: "Acme Corp",
          my_roles: ["project_administrator", "stakeholder"],
        }),
      ],
    }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    // p1: manager + stakeholder held -> manager alone (top tier wins).
    await expect(canvas.getByText("Your roles: Project manager")).toBeInTheDocument();
    // p2: administrator + stakeholder held, no manager -> both shown (tied tier).
    await expect(canvas.getByText("Your roles: Project administrator, Stakeholder")).toBeInTheDocument();
  },
};

export const EmptyState: Story = {
  beforeEach: () => mockProjectListApis({ orgs: [org({})], projects: [] }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("No projects to show.")).toBeInTheDocument());
  },
};

/** Style guide "Pattern: modal dialog for entity create/rename": "New project" opens a `Modal`, not an inline block that reflows the list. */
export const CreateProjectFormOpens: Story = {
  beforeEach: () => {
    mockProjectListApis({ orgs: [org({})], projects: singleOrgProjects });
    mockCreationModules({ can_choose: false, modules: [] });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());

    const body = within(document.body);
    await expect(body.queryByRole("dialog")).not.toBeInTheDocument();

    await userEvent.click(canvas.getByRole("button", { name: /New project/ }));
    const dialog = body.getByRole("dialog", { name: "New project" });
    const createButton = within(dialog).getByRole("button", { name: "Create" });
    await expect(createButton).toBeDisabled();
    await userEvent.type(within(dialog).getByLabelText("Name"), "New Project");
    await expect(createButton).toBeEnabled();
  },
};

const CREATION_MODULES = {
  can_choose: true,
  modules: [
    {
      module_key: "compliance", name: "Compliance", effective_enabled: true, org_default_enabled: true, org_hard_enabled: true,
      has_project_override: true, project_override_enabled: true, sub_components: [],
    },
    {
      module_key: "risk_management", name: "Risk Management", effective_enabled: false, org_default_enabled: false, org_hard_enabled: true,
      has_project_override: true, project_override_enabled: false, sub_components: [],
    },
  ],
};

/** Answers the Modules step's preview and records the create request; any other post resolves as a created project. */
function mockCreationModules(creation: unknown = CREATION_MODULES) {
  return spyOn(api, "post").mockImplementation(async (path: string) =>
    path.endsWith("/creation-modules") ? creation : { id: "new-project" });
}

/** With modules to choose, New project has two steps: Details (Next, or Create to keep the starting modules) and Modules. */
export const CreateProjectHasAModulesStep: Story = {
  beforeEach: () => {
    mockProjectListApis({ orgs: [org({})], projects: singleOrgProjects });
    mockCreationModules();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: /New project/ }));
    const dialog = within(document.body).getByRole("dialog", { name: "New project" });
    await userEvent.type(within(dialog).getByLabelText("Name"), "Two Steps");
    await userEvent.click(await within(dialog).findByRole("button", { name: "Next" }));
    await expect(within(dialog).getByRole("heading", { name: "Modules" })).toBeInTheDocument();
    await expect(within(dialog).getByRole("switch", { name: "Enable Risk Management for this project" })).not.toBeChecked();
    await userEvent.click(within(dialog).getByRole("button", { name: "Back" }));
    await expect(within(dialog).getByLabelText("Name")).toHaveValue("Two Steps");
  },
};

/** On the Modules step the typed details are not on screen, yet closing the dialog still asks before discarding them. */
export const ClosingTheModulesStepAsksBeforeDiscarding: Story = {
  beforeEach: () => {
    mockProjectListApis({ orgs: [org({})], projects: singleOrgProjects });
    mockCreationModules();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: /New project/ }));
    const dialog = within(document.body).getByRole("dialog", { name: "New project" });
    await userEvent.type(within(dialog).getByLabelText("Name"), "Kept Details");
    await userEvent.click(await within(dialog).findByRole("button", { name: "Next" }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Close" }));
    await expect(within(document.body).getByRole("button", { name: "Discard changes" })).toBeInTheDocument();
  },
};

/** The chosen switches are sent as `modules`, and only those that differ from the starting state. */
export const CreateProjectSendsTheChosenModules: Story = {
  beforeEach: () => {
    mockProjectListApis({ orgs: [org({})], projects: singleOrgProjects });
    mockCreationModules();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: /New project/ }));
    const dialog = within(document.body).getByRole("dialog", { name: "New project" });
    await userEvent.type(within(dialog).getByLabelText("Name"), "With Risk");
    await userEvent.click(await within(dialog).findByRole("button", { name: "Next" }));
    await userEvent.click(within(dialog).getByRole("switch", { name: "Enable Risk Management for this project" }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Create" }));
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        "/api/v1/projects",
        expect.objectContaining({ name: "With Risk", modules: { risk_management: { enabled: true, sub_components: {} } } }),
      ));
  },
};

/** Create on the Details step keeps the starting modules: nothing is sent for them. */
export const CreateWithTheStartingModules: Story = {
  beforeEach: () => {
    mockProjectListApis({ orgs: [org({})], projects: singleOrgProjects });
    mockCreationModules();
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: /New project/ }));
    const dialog = within(document.body).getByRole("dialog", { name: "New project" });
    await userEvent.type(within(dialog).getByLabelText("Name"), "Defaults");
    await within(dialog).findByRole("button", { name: "Next" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Create" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/api/v1/projects", expect.objectContaining({ name: "Defaults", modules: {} })));
  },
};

/** Resolves the Modules step's preview a story holds back. */
let releaseCreationModules: (creation: unknown) => void = () => {};

/** Until it is known whether there is a Modules step, the main button is unavailable, so it cannot turn from Create into Next under a click. */
export const CreateWaitsUntilTheStepsAreKnown: Story = {
  beforeEach: () => {
    mockProjectListApis({ orgs: [org({})], projects: singleOrgProjects });
    const pending = new Promise<unknown>((resolve) => { releaseCreationModules = resolve; });
    spyOn(api, "post").mockImplementation(async (path: string) => (path.endsWith("/creation-modules") ? pending : { id: "new-project" }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: /New project/ }));
    const dialog = within(within(document.body).getByRole("dialog", { name: "New project" }));
    await userEvent.type(await dialog.findByLabelText("Name"), "Early");
    const early = dialog.getByRole("button", { name: "Create" });
    await expect(early).toBeDisabled();
    releaseCreationModules(CREATION_MODULES);
    const next = await waitFor(() => { const button = dialog.getByRole("button", { name: "Next" }); expect(button).toBeEnabled(); return button; });
    await expect(next).not.toBe(early);
    await expect(dialog.getByRole("button", { name: "Create" })).toBeEnabled();
  },
};

/** A creator who may not choose modules sees no steps, and Create is the one primary button. */
export const NoModulesStepWithoutTheRightToChoose: Story = {
  beforeEach: () => {
    mockProjectListApis({ orgs: [org({})], projects: singleOrgProjects });
    mockCreationModules({ can_choose: false, modules: [] });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: /New project/ }));
    const dialog = within(document.body).getByRole("dialog", { name: "New project" });
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/api/v1/projects/creation-modules", expect.anything()));
    await expect(within(dialog).queryByRole("list", { name: "New project steps" })).not.toBeInTheDocument();
    await expect(within(dialog).queryByRole("button", { name: "Next" })).not.toBeInTheDocument();
    await expect(within(dialog).getByRole("button", { name: "Create" })).toBeInTheDocument();
  },
};

/** Resolves the organisation list a story holds back, so a story can open the dialog before the organisations are known. */
let releaseOrganisations: (orgs: Organization[]) => void = () => {};

/** The dialog draws its fields only once the organisations are known, so a picker that arrives late cannot take the focus from a typed field. */
export const CreateProjectWaitsForOrganisationsBeforeDrawingFields: Story = {
  beforeEach: () => {
    const pendingOrgs = new Promise<Organization[]>((resolve) => { releaseOrganisations = resolve; });
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/module-filter-options")) return MODULE_OPTIONS;
      if (path.includes("/orgs?mine=true")) return pendingOrgs;
      if (path.includes("templates_only=true")) return [];
      return singleOrgProjects;
    });
    spyOn(api, "getPage").mockResolvedValue({ items: singleOrgProjects, total: singleOrgProjects.length });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: /New project/ }));
    const dialog = within(document.body).getByRole("dialog", { name: "New project" });
    await expect(within(dialog).getByRole("status")).toHaveTextContent("Loading");
    await expect(within(dialog).queryByLabelText("Name")).not.toBeInTheDocument();

    releaseOrganisations([org({ id: "org-1", name: "Acme Corp" }), org({ id: "org-2", name: "Beta Inc" })]);
    const name = await within(dialog).findByLabelText("Name");
    await userEvent.type(name, "Typed once");
    await expect(name).toHaveValue("Typed once");
  },
};

/** A manual-assignment organisation asks for the code on the form, states the rule, and sends it upper-cased. */
export const CreateProjectAsksForCodeUnderManualAssignment: Story = {
  beforeEach: () => {
    mockProjectListApis({
      orgs: [org({ project_code_policy: { kind: "letters", min_length: 3, max_length: 4, assignment: "manual", locked: false } })],
      projects: singleOrgProjects,
    });
    mockCreationModules({ can_choose: false, modules: [] });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: /New project/ }));
    const dialog = within(document.body).getByRole("dialog", { name: "New project" });
    await expect(within(dialog).getByText(/3 to 4 letters, no spaces or hyphens/)).toBeInTheDocument();
    await userEvent.type(within(dialog).getByLabelText("Name"), "Rail Upgrade");
    // The name alone is not enough: the code is required.
    await expect(within(dialog).getByRole("button", { name: "Create" })).toBeDisabled();
    await userEvent.type(within(dialog).getByLabelText("Code"), "rup");
    await userEvent.click(within(dialog).getByRole("button", { name: "Create" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/api/v1/projects", expect.objectContaining({ code: "RUP" })));
  },
};

/** Under automatic assignment there is no code field, only help on Name, and no code is sent. */
export const CreateProjectHasNoCodeFieldUnderAutomaticAssignment: Story = {
  beforeEach: () => {
    mockProjectListApis({ orgs: [org({})], projects: singleOrgProjects });
    mockCreationModules({ can_choose: false, modules: [] });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: /New project/ }));
    const dialog = within(document.body).getByRole("dialog", { name: "New project" });
    await expect(within(dialog).queryByLabelText("Code")).not.toBeInTheDocument();
    await userEvent.hover(within(dialog).getByRole("button", { name: "Help: Name" }));
    await expect(within(document.body).getByText(/assigned automatically from the name/)).toBeInTheDocument();
    await userEvent.type(within(dialog).getByLabelText("Name"), "Rail Upgrade");
    await userEvent.click(within(dialog).getByRole("button", { name: "Create" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/api/v1/projects", expect.objectContaining({ code: null })));
  },
};

/** Creating shows a success toast and navigates to the new project (Principle 7); the toast is mounted at the app root so it survives the navigation. */
export const CreateProjectShowsToast: Story = {
  beforeEach: () => {
    mockProjectListApis({ orgs: [org({})], projects: singleOrgProjects });
    mockCreationModules({ can_choose: false, modules: [] });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: /New project/ }));
    const dialog = within(document.body).getByRole("dialog", { name: "New project" });
    await userEvent.type(within(dialog).getByLabelText("Name"), "New Project");
    await userEvent.click(within(dialog).getByRole("button", { name: "Create" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/api/v1/projects", expect.objectContaining({ name: "New Project" })));
    await expect(within(document.body).getByText("Project created")).toBeInTheDocument();
  },
};

/** The create form takes the Project report name too (with its help); it is sent only when filled in. */
export const CreateProjectTakesAReportName: Story = {
  beforeEach: () => {
    mockProjectListApis({ orgs: [org({})], projects: singleOrgProjects });
    mockCreationModules({ can_choose: false, modules: [] });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: /New project/ }));
    const dialog = within(document.body).getByRole("dialog", { name: "New project" });
    await expect(within(dialog).getByRole("button", { name: "Help: Project report name" })).toBeInTheDocument();
    await userEvent.type(within(dialog).getByLabelText("Name"), "A Programme With A Long Name");
    await userEvent.type(within(dialog).getByLabelText("Project report name"), "Programme");
    await userEvent.click(within(dialog).getByRole("button", { name: "Create" }));
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith("/api/v1/projects", expect.objectContaining({ report_name: "Programme" })),
    );
  },
};

/** Cancelling the modal creates nothing and leaves the list untouched. */
export const CreateProjectModalCancel: Story = {
  beforeEach: () => {
    mockProjectListApis({ orgs: [org({})], projects: singleOrgProjects });
    mockCreationModules({ can_choose: false, modules: [] });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: /New project/ }));
    const dialog = within(document.body).getByRole("dialog", { name: "New project" });
    await userEvent.type(within(dialog).getByLabelText("Name"), "Discarded Project");
    await userEvent.click(within(dialog).getByRole("button", { name: "Close" }));
    await userEvent.click(within(document.body).getByRole("button", { name: "Discard changes" }));

    await expect(within(document.body).queryByRole("dialog")).not.toBeInTheDocument();
    await expect(api.post).not.toHaveBeenCalledWith("/api/v1/projects", expect.anything());
  },
};

/** Import is its own dialog, reached from the New project split button: it takes the organisation, name,
 * summary and file, shows none of the create-only fields, and creates nothing through the create endpoint. */
export const ImportProjectIsASeparateDialog: Story = {
  beforeEach: () => {
    mockProjectListApis({
      orgs: [org({ default_template_project_id: null })],
      projects: [
        ...singleOrgProjects,
        buildProjectListItem({ id: "tpl1", name: "Standard Template", organization_id: "org-1", organization_name: "Acme Corp", is_template: true }),
      ],
    });
    mockCreationModules({ can_choose: false, modules: [] });
    spyOn(api, "postFile").mockImplementation(async (path: string) =>
      path.endsWith("/preview")
        ? { people: [{ email: "alex@old.example", display_name: "Alex Morgan", resolution: "stand_in", member_id: null, member_name: null }] }
        : { project: { id: "imported" }, warnings: [] });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "More options" }));
    await userEvent.click(within(document.body).getByRole("menuitem", { name: "Import project" }));
    const dialog = within(document.body).getByRole("dialog", { name: "Import project" });

    await expect(within(dialog).queryByText("Create from template")).not.toBeInTheDocument();
    await expect(within(dialog).queryByLabelText("Project report name")).not.toBeInTheDocument();
    const importButton = within(dialog).getByRole("button", { name: "Import" });
    await expect(importButton).toBeDisabled();
    await expect(requiredCaptions(dialog)).toEqual(["Name", "Project bundle (.zip)"]);

    await userEvent.type(within(dialog).getByLabelText("Name"), "Restored Project");
    const fileInput = dialog.querySelector('input[type="file"]') as HTMLInputElement;
    await userEvent.upload(fileInput, new File(["zip"], "bundle.zip", { type: "application/zip" }));
    await expect(importButton).toBeEnabled();
    // The People step lists whom the bundle names and how each would be recorded in the chosen organisation.
    await expect(await within(dialog).findByRole("table", { name: "People in the bundle" })).toBeInTheDocument();
    await expect(within(dialog).getByText("alex@old.example")).toBeInTheDocument();
    await userEvent.click(importButton);
    await waitFor(() =>
      expect(api.postFile).toHaveBeenCalledWith(
        "/api/v1/projects/import", expect.any(File),
        expect.objectContaining({ organization_id: "org-1", name: "Restored Project", people: '{"mapping":{},"keep_original_email":false}' }),
      ),
    );
    await expect(api.post).not.toHaveBeenCalled();
  },
};

/** An import the server refuses stays open and shows the error. */
export const ImportProjectShowsTheError: Story = {
  beforeEach: () => {
    mockProjectListApis({ orgs: [org({})], projects: singleOrgProjects });
    spyOn(api, "postFile").mockImplementation(async (path: string) => {
      if (path.endsWith("/preview")) return { people: [] };
      throw new Error("The file is not a project export.");
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "More options" }));
    await userEvent.click(within(document.body).getByRole("menuitem", { name: "Import project" }));
    const dialog = within(document.body).getByRole("dialog", { name: "Import project" });
    await userEvent.type(within(dialog).getByLabelText("Name"), "Broken");
    await userEvent.upload(dialog.querySelector('input[type="file"]') as HTMLInputElement, new File(["x"], "bad.zip", { type: "application/zip" }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Import" }));
    await expect(await within(dialog).findByText("The file is not a project export.")).toBeInTheDocument();
  },
};

/** Templates are left out of the list until "Show templates" is ticked, and a template carries a badge. */
export const TemplatesShowOnlyWhenAskedAndAreBadged: Story = {
  beforeEach: () =>
    mockProjectListApis({
      orgs: [org({})],
      projects: [
        ...singleOrgProjects,
        buildProjectListItem({ id: "tpl1", name: "Standard Template", organization_id: "org-1", organization_name: "Acme Corp", is_template: true }),
      ],
    }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await expect(canvas.queryByText("Standard Template")).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("checkbox", { name: "Show templates" }));
    await waitFor(() => expect(canvas.getByText("Standard Template")).toBeInTheDocument());
    await expect(canvas.getByText("Template")).toBeInTheDocument();
    await expect(api.getPage).toHaveBeenCalledWith(expect.stringContaining("include_templates=true"));
  },
};

/** An organisation default template the person cannot see in the list is still offered, under a generic name. */
export const UnseenDefaultTemplateIsOffered: Story = {
  beforeEach: () => {
    mockProjectListApis({ orgs: [org({ default_template_project_id: "hidden-tpl" })], projects: singleOrgProjects });
    mockCreationModules({ can_choose: false, modules: [] });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: /New project/ }));
    const dialog = within(document.body).getByRole("dialog", { name: "New project" });
    const select = within(dialog).getByLabelText("Create from template") as HTMLSelectElement;
    await waitFor(() => expect(select.value).toBe("hidden-tpl"));
    await expect(within(select).getByRole("option", { name: "Organisation default template" })).toBeInTheDocument();
    await userEvent.type(within(dialog).getByLabelText("Name"), "From Default");
    await userEvent.click(within(dialog).getByRole("button", { name: "Create" }));
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith("/api/v1/projects", expect.objectContaining({ template_project_id: "hidden-tpl", use_template: true })),
    );
  },
};

/** The person's default organisation (Preferences) is where New project starts; a stale one falls back to the first. */
export const CreateProjectStartsOnTheDefaultOrganisation: Story = {
  // Innermost decorator: replaces the signed-in user the meta decorator provides.
  decorators: [withStatefulAuth(buildUser({ is_server_admin: false, ui_preferences: { default_new_project_organization_id: "org-2" } }))],
  beforeEach: () => mockProjectListApis({ orgs: [org({ id: "org-1", name: "Acme Corp" }), org({ id: "org-2", name: "Beta Inc" })], projects: singleOrgProjects }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: /New project/ }));
    const dialog = within(document.body).getByRole("dialog", { name: "New project" });
    await waitFor(() => expect((within(dialog).getByLabelText(/Organisation/) as HTMLSelectElement).value).toBe("org-2"));
  },
};

export const CreateProjectIgnoresAStaleDefaultOrganisation: Story = {
  // Innermost decorator: replaces the signed-in user the meta decorator provides.
  decorators: [withStatefulAuth(buildUser({ is_server_admin: false, ui_preferences: { default_new_project_organization_id: "gone" } }))],
  beforeEach: () => mockProjectListApis({ orgs: [org({ id: "org-1", name: "Acme Corp" }), org({ id: "org-2", name: "Beta Inc" })], projects: singleOrgProjects }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: /New project/ }));
    const dialog = within(document.body).getByRole("dialog", { name: "New project" });
    await waitFor(() => expect((within(dialog).getByLabelText(/Organisation/) as HTMLSelectElement).value).toBe("org-1"));
  },
};

/** New project reads organisation, rule, template, then name; switching organisation re-offers that organisation's templates. */
export const NewProjectFieldOrderIsOrganisationTemplateName: Story = {
  beforeEach: () => {
    mockProjectListApis({
      orgs: [org({ id: "org-1", name: "Acme Corp" }), org({ id: "org-2", name: "Beta Inc" })],
      projects: [
        ...singleOrgProjects,
        buildProjectListItem({ id: "tpl1", name: "Standard Template", organization_id: "org-1", organization_name: "Acme Corp", is_template: true }),
      ],
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: /New project/ }));
    const dialog = within(document.body).getByRole("dialog", { name: "New project" });
    const top = (el: Element) => el.getBoundingClientRect().top;
    const organisation = within(dialog).getByLabelText(/Organisation/);
    const template = within(dialog).getByLabelText("Create from template");
    const rule = document.body.querySelector(".form-divider") as HTMLElement;
    await expect(top(organisation)).toBeLessThan(top(rule));
    await expect(top(rule)).toBeLessThan(top(template));
    await expect(Boolean(template.compareDocumentPosition(within(dialog).getByLabelText("Name")) & Node.DOCUMENT_POSITION_FOLLOWING)).toBe(true);
    await expect(organisation).toHaveFocus();
    await userEvent.selectOptions(organisation, "org-2");
    await waitFor(() => expect(within(dialog).queryByLabelText("Create from template")).not.toBeInTheDocument());
  },
};

/** Choosing "None" for the template is explicit: the organisation's default template would otherwise apply. */
export const NoTemplateChoiceIsSentExplicitly: Story = {
  beforeEach: () => {
    mockProjectListApis({
      orgs: [org({ default_template_project_id: "tpl1" })],
      projects: [
        ...singleOrgProjects,
        buildProjectListItem({ id: "tpl1", name: "Standard Template", organization_id: "org-1", organization_name: "Acme Corp", is_template: true }),
      ],
    });
    mockCreationModules({ can_choose: false, modules: [] });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: /New project/ }));
    const dialog = within(document.body).getByRole("dialog", { name: "New project" });
    await userEvent.type(within(dialog).getByLabelText("Name"), "Blank One");
    await userEvent.selectOptions(within(dialog).getByLabelText("Create from template"), "");
    await userEvent.click(within(dialog).getByRole("button", { name: "Create" }));
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        "/api/v1/projects", expect.objectContaining({ template_project_id: null, use_template: false }),
      ),
    );
  },
};

/** can_be_parent (docs/decisions.md) defaults to false: with nothing eligible in the organisation the "Parent project" field is not rendered. */
export const CreateProjectHidesParentFieldWithNoEligibleCandidates: Story = {
  beforeEach: () => {
    mockProjectListApis({ orgs: [org({})], projects: singleOrgProjects });
    mockCreationModules({ can_choose: false, modules: [] });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: /New project/ }));
    const dialog = within(document.body).getByRole("dialog", { name: "New project" });
    await expect(within(dialog).queryByText("Parent project")).not.toBeInTheDocument();
    await expect(within(dialog).queryByText("Nesting")).not.toBeInTheDocument();
  },
};

/** Once a project in the organisation has opted in (can_be_parent), the field appears and offers it. */
export const CreateProjectOffersEligibleParent: Story = {
  beforeEach: () => {
    mockProjectListApis({
      orgs: [org({})],
      projects: [...singleOrgProjects, buildProjectListItem({ id: "p3", name: "Eligible Parent", organization_id: "org-1", organization_name: "Acme Corp", can_be_parent: true })],
    });
    mockCreationModules({ can_choose: false, modules: [] });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: /New project/ }));
    const dialog = within(document.body).getByRole("dialog", { name: "New project" });
    // Parent, inheritance and mirrored role sit in one group that starts collapsed.
    await expect(within(dialog).queryByText("Parent project")).not.toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Nesting section" }));
    await expect(within(dialog).getByText("Parent project")).toBeInTheDocument();
    // Not offered: opted-out sibling projects.
    await expect(within(dialog).queryByRole("option", { name: "Beacon Mobile" })).not.toBeInTheDocument();
    await expect(within(dialog).getByRole("option", { name: "Eligible Parent" })).toBeInTheDocument();
  },
};

// Organisation administrators: the filter that adds projects they are not a member of.
const unjoinedProject = buildUnjoinedProjectListItem({ id: "u1", name: "Hidden Ledger", organization_name: "Acme Corp" });

function mockUnjoinedApis(opts: { canIncludeUnjoined: boolean }) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/module-filter-options")) return [];
    if (path.includes("/orgs?mine=true")) return [org({})];
    if (path.includes("/effective-members") || path.includes("/group-roles") || path.includes("/pending-invites")) return [];
    if (path.includes("/module-roles")) return [];
    if (path.includes("/orgs/org-1/groups")) return [];
    return singleOrgProjects;
  });
  spyOn(api, "getPage").mockImplementation(async (path: string) => {
    const items = path.includes("/orgs/org-1/users") ? [] : path.includes("include_unjoined=true") ? [...singleOrgProjects, unjoinedProject] : singleOrgProjects;
    return { items, total: items.length, canIncludeUnjoined: opts.canIncludeUnjoined };
  });
}

export const UnjoinedFilterAbsentForNonAdministrator: Story = {
  beforeEach: () => mockUnjoinedApis({ canIncludeUnjoined: false }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    await expect(canvas.queryByRole("checkbox", { name: "Include projects I am not a member of" })).not.toBeInTheDocument();
  },
};

/** Off by default; ticking it adds the non-member rows, which are muted, labelled and not links. */
export const UnjoinedFilterAddsNonMemberRows: Story = {
  beforeEach: () => mockUnjoinedApis({ canIncludeUnjoined: true }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Atlas Platform")).toBeInTheDocument());
    const filter = canvas.getByRole("checkbox", { name: "Include projects I am not a member of" });
    await expect(filter).not.toBeChecked();
    await expect(canvas.queryByText("Hidden Ledger")).not.toBeInTheDocument();

    await userEvent.click(filter);
    await waitFor(() => expect(canvas.getByText("Hidden Ledger")).toBeInTheDocument());
    await expect(canvas.getByText("Not a member")).toBeInTheDocument();
    await expect(canvas.queryByRole("link", { name: "Hidden Ledger" })).not.toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: "Atlas Platform" })).toBeInTheDocument();
  },
};

/** The same rows in the list view, with the gear in the first column. */
export const UnjoinedRowInListView: Story = {
  beforeEach: () => mockUnjoinedApis({ canIncludeUnjoined: true }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("checkbox", { name: "Include projects I am not a member of" }));
    await waitFor(() => expect(canvas.getByText("Hidden Ledger")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "List view" }));
    const row = canvas.getByText("Hidden Ledger").closest("tr")!;
    await expect(within(row).getByText("Not a member")).toBeInTheDocument();
    await expect(within(row).getByRole("button", { name: "Manage users of Hidden Ledger" })).toBeInTheDocument();
  },
};

/** The gear opens the shared Manage users dialog for the project. */
export const UnjoinedGearOpensManageUsers: Story = {
  beforeEach: () => mockUnjoinedApis({ canIncludeUnjoined: true }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("checkbox", { name: "Include projects I am not a member of" }));
    await waitFor(() => expect(canvas.getByText("Hidden Ledger")).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "Manage users of Hidden Ledger" }));
    await expect(await within(document.body).findByRole("dialog", { name: "Manage users — Hidden Ledger" })).toBeInTheDocument();
  },
};

export const LightTheme: Story = { ...SingleOrgTilesView, globals: { theme: "light" } };
export const DarkTheme: Story = { ...SingleOrgTilesView, globals: { theme: "dark" } };

/** "Module in use" narrows the list to the projects in which a module, or part of one, is in effect. */
export const FiltersByModuleInUse: Story = {
  beforeEach: () => mockProjectListApis({ orgs: [org({})], projects: singleOrgProjects }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const filter = await canvas.findByRole("combobox", { name: "Module in use" });
    await expect(filter).toHaveValue("");
    await userEvent.selectOptions(filter, "traceability:traceability_matrices");
    await waitFor(() =>
      expect(api.getPage).toHaveBeenCalledWith(expect.stringContaining("module=traceability%3Atraceability_matrices")),
    );
  },
};
