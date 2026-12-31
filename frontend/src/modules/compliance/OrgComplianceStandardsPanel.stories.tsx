import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import type { Organization } from "../../api/types";
import { buildUser, withAuth, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { OrgComplianceStandardsPanel } from "./OrgComplianceStandardsPanel";
import { expectTilesShowTheRows } from "../../testing/tileView";
import type { ProjectComplianceStatus } from "./types";

const ORG_ID = "org-1";
const ORG = { id: ORG_ID, name: "Acme" } as Organization;
const OTHER_ORG = { id: "org-2", name: "Globex" } as Organization;

const STATUS_ROWS: ProjectComplianceStatus[] = [
  {
    project_compliance_id: "pc-1", project_id: "proj-1", project_name: "Alpha Bridge", standard_id: "std-1",
    standard_reference: "ISO-27001", standard_name: "ISO 27001", standard_version_id: "ver-1", version_label: "v1.0",
    target_compliance_date: null, assigned_at: "2026-01-01T00:00:00Z",
    total_requirements: 10, applicable_count: 10, not_applicable_count: 0,
    counts_by_status: { compliant: 10 }, compliance_percentage: 100,
    has_non_compliant: false, not_yet_assessed: false, overall_compliance_state: "compliant", overall_approval_state: "approved",
  },
  {
    project_compliance_id: "pc-2", project_id: "proj-2", project_name: "Beta Tunnel", standard_id: "std-1",
    standard_reference: "ISO-27001", standard_name: "ISO 27001", standard_version_id: "ver-1", version_label: "v1.0",
    target_compliance_date: null, assigned_at: "2026-01-01T00:00:00Z",
    total_requirements: 10, applicable_count: 10, not_applicable_count: 0,
    counts_by_status: { compliant: 6, non_compliant: 2, in_progress: 2 }, compliance_percentage: 60,
    has_non_compliant: true, not_yet_assessed: false, overall_compliance_state: "non_compliant", overall_approval_state: "assessed",
  },
  {
    project_compliance_id: "pc-3", project_id: "proj-2", project_name: "Beta Tunnel", standard_id: "std-2",
    standard_reference: "EMC-1", standard_name: "EMC/EMF Standard", standard_version_id: "ver-2", version_label: "v2.0",
    target_compliance_date: null, assigned_at: "2026-01-01T00:00:00Z",
    total_requirements: 5, applicable_count: 5, not_applicable_count: 0,
    counts_by_status: { in_progress: 5 }, compliance_percentage: 40,
    has_non_compliant: false, not_yet_assessed: false, overall_compliance_state: "in_progress", overall_approval_state: "needs_assessment",
  },
];

function mockApis(rows: ProjectComplianceStatus[]) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.includes("/project-compliance")) return rows;
    if (path === `/api/v1/projects?organization_id=${ORG_ID}`) return [{ id: "proj-1", name: "Alpha Bridge" }, { id: "proj-3", name: "Gamma Pass" }];
    if (path.includes("/versions")) return [{ id: "ver-9", standard_id: "std-1", version_number: 9, version_label: "v9.0", status: "active" }];
    if (path.includes("/standards?")) return [{ id: "std-1", reference: "ISO-27001", name: "ISO 27001", is_withdrawn: false }];
    throw new Error(`unmocked GET: ${path}`);
  });
}

const DEFAULT_PATH = "/standards/by-standard?org=org-1";

const meta: Meta<typeof OrgComplianceStandardsPanel> = {
  title: "Modules/Compliance/OrgComplianceStandardsPanel",
  component: OrgComplianceStandardsPanel,
  decorators: [withToast(), withAuth(buildUser())],
  args: { frame: { tabs: undefined, contentProps: undefined, orgFilter: undefined, orgs: [ORG], showOrg: false } },
};
export default meta;

type Story = StoryObj<typeof OrgComplianceStandardsPanel>;

export const GroupedByStandard: Story = {
  decorators: [withRouter(DEFAULT_PATH)],
  beforeEach: () => mockApis(STATUS_ROWS),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("table")).toBeInTheDocument());
    const table = within(canvas.getByRole("table"));
    await expect(table.getByText(/ISO-27001 — ISO 27001/)).toBeInTheDocument();
    await expect(table.getByText(/EMC-1 — EMC\/EMF Standard/)).toBeInTheDocument();

    // 39a: a borderless disclosure toggle, not a bordered `.btn` chip.
    const toggle = canvas.getByRole("button", { name: /Expand projects for ISO-27001/ });
    await expect(toggle).toHaveClass("disclosure-toggle");
    await expect(toggle).not.toHaveClass("btn");

    // Drilling down expands the underlying projects, nested one level
    // under their (single, shared) version heading — 39c/39d.
    await userEvent.click(toggle);
    await waitFor(() => expect(table.getByRole("heading", { name: "v1.0" })).toBeInTheDocument());
    await expect(table.getByRole("link", { name: "Alpha Bridge" })).toBeInTheDocument();
    await expect(table.getByRole("link", { name: "Beta Tunnel" })).toBeInTheDocument();
  },
};

/** The rows as tiles, and back. */
export const RowsAsTiles: Story = {
  ...GroupedByStandard,
  decorators: [withRouter(DEFAULT_PATH), withStatefulAuth(buildUser())],
  play: async ({ canvasElement }) => expectTilesShowTheRows(canvasElement, "Compliance standards"),
};

/** Reading two organisations joins their assignments, and each standard row states its organisation. */
export const EveryOrganisationAtOnce: Story = {
  args: { frame: { tabs: undefined, contentProps: undefined, orgFilter: undefined, orgs: [ORG, OTHER_ORG], showOrg: true } },
  decorators: [withRouter("/standards/by-standard")],
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.startsWith(`/api/v1/orgs/${ORG_ID}/`) && path.includes("/project-compliance")) return [STATUS_ROWS[0]];
      if (path.startsWith("/api/v1/orgs/org-2/") && path.includes("/project-compliance")) {
        return [{ ...STATUS_ROWS[0], project_compliance_id: "pc-9", standard_id: "std-9", standard_reference: "SOC-2", standard_name: "SOC 2", project_id: "proj-9", project_name: "Globex Plant" }];
      }
      throw new Error(`unmocked GET: ${path}`);
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = within(await canvas.findByRole("table"));
    await expect(table.getByText(/ISO-27001 — ISO 27001/)).toBeInTheDocument();
    await expect(table.getByText(/SOC-2 — SOC 2/)).toBeInTheDocument();
    // The organisation is a column of its own, not text inside the standard's button.
    await expect(table.getByRole("columnheader", { name: "Organisation" })).toBeInTheDocument();
    await expect(table.getByRole("cell", { name: "Acme" })).toBeInTheDocument();
    await expect(table.getByRole("cell", { name: "Globex" })).toBeInTheDocument();
    // A report is generated for one organisation, so no Export is offered while several are read.
    await expect(canvas.queryByRole("button", { name: "Export" })).not.toBeInTheDocument();
  },
};

/** A standard assigned to projects on two different versions
 * groups its expanded row as Standard -> Version -> Project, each version
 * listing only the projects actually on it. */
export const GroupedByStandardWithMultipleVersions: Story = {
  decorators: [withRouter(DEFAULT_PATH)],
  beforeEach: () =>
    mockApis([
      STATUS_ROWS[0],
      {
        ...STATUS_ROWS[0],
        project_compliance_id: "pc-4",
        project_id: "proj-3",
        project_name: "Gamma Reactor",
        standard_version_id: "ver-1b",
        version_label: "v2.0",
      },
    ]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("table")).toBeInTheDocument());
    const table = within(canvas.getByRole("table"));
    await userEvent.click(canvas.getByRole("button", { name: /Expand projects for ISO-27001/ }));

    // With more than one version behind the standard, each is a collapsible sub-group, collapsed by default (the single-version
    // case in `GroupedByStandard` has no toggle and is pre-expanded).
    const v1Toggle = table.getByRole("button", { name: /Expand projects for v1.0/ });
    const v2Toggle = table.getByRole("button", { name: /Expand projects for v2.0/ });
    await expect(v1Toggle).toBeInTheDocument();
    await expect(v2Toggle).toBeInTheDocument();
    await expect(table.queryByRole("link", { name: "Alpha Bridge" })).not.toBeInTheDocument();

    await userEvent.click(v1Toggle);
    await userEvent.click(v2Toggle);

    // Each version's group lists only its own project, not the other's.
    const v1Group = v1Toggle.closest("li") as HTMLElement;
    await waitFor(() => expect(within(v1Group).getByRole("link", { name: "Alpha Bridge" })).toBeInTheDocument());
    await expect(within(v1Group).queryByRole("link", { name: "Gamma Reactor" })).not.toBeInTheDocument();

    const v2Group = v2Toggle.closest("li") as HTMLElement;
    await expect(within(v2Group).getByRole("link", { name: "Gamma Reactor" })).toBeInTheDocument();
    await expect(within(v2Group).queryByRole("link", { name: "Alpha Bridge" })).not.toBeInTheDocument();
  },
};

export const FilterByProject: Story = {
  decorators: [withRouter(DEFAULT_PATH)],
  beforeEach: () => mockApis(STATUS_ROWS),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("table")).toBeInTheDocument());
    let table = within(canvas.getByRole("table"));
    await expect(table.getByText(/ISO-27001/)).toBeInTheDocument();

    await userEvent.selectOptions(canvas.getByLabelText("Project"), "proj-1");
    table = within(canvas.getByRole("table"));
    await waitFor(() => expect(table.queryByText(/EMC-1/)).not.toBeInTheDocument());
    await expect(table.getByText(/ISO-27001/)).toBeInTheDocument();
  },
};

/** The "Group by" pivot and its URL-driven initial state (`?groupBy=project&state=non_compliant`), so `OrgComplianceWidgets.tsx`'s
 * "Non-compliant projects" tile can link into a pre-filtered, project-pivoted view. */
export const GroupedByProjectViaUrl: Story = {
  decorators: [withRouter(`${DEFAULT_PATH}&groupBy=project&state=non_compliant`)],
  beforeEach: () => mockApis(STATUS_ROWS),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("table")).toBeInTheDocument());
    const table = within(canvas.getByRole("table"));
    // Only Beta Tunnel has a non-compliant row (its ISO-27001 assignment) —
    // Alpha Bridge (compliant) and Beta Tunnel's own EMC-1 (in-progress) are
    // filtered out, and the grouping key is the project, not the standard.
    await expect(table.getByText(/Beta Tunnel/)).toBeInTheDocument();
    await expect(table.queryByText(/Alpha Bridge/)).not.toBeInTheDocument();
    await expect(table.queryByText(/EMC-1/)).not.toBeInTheDocument();
    await expect(canvas.getByRole("columnheader", { name: "Project" })).toBeInTheDocument();

    await userEvent.click(canvas.getByRole("button", { name: /Expand standards for Beta Tunnel/ }));
    await waitFor(() => expect(table.getByText(/ISO-27001 — ISO 27001/)).toBeInTheDocument());
  },
};

/** The "Export" trigger scopes its download to this panel's
 * current Standard/Standard version/Project filters, so the exported
 * report matches what's on screen rather than the whole organisation. */
export const ExportPassesActiveFiltersAsQueryParams: Story = {
  decorators: [withRouter(DEFAULT_PATH)],
  beforeEach: () => {
    mockApis(STATUS_ROWS);
    spyOn(api, "getForBlob").mockResolvedValue(new Blob(["csv"], { type: "text/csv" }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("table")).toBeInTheDocument());
    await userEvent.selectOptions(canvas.getByLabelText("Standard"), "std-1");
    await userEvent.selectOptions(canvas.getByLabelText("Project"), "proj-2");

    await userEvent.click(canvas.getByRole("button", { name: "Export" }));
    const menu = within(document.body).getByRole("dialog", { name: "Export" });
    await userEvent.click(within(menu).getByRole("menuitem", { name: "Download CSV report" }));
    await waitFor(() => expect(api.getForBlob).toHaveBeenCalledWith(
      `/api/v1/orgs/${ORG_ID}/modules/compliance/reports?format=csv&project_id=proj-2&standard_id=std-1`
    ));
  },
};

export const NoAssignments: Story = {
  decorators: [withRouter(DEFAULT_PATH)],
  beforeEach: () => mockApis([]),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText(/No compliance assignments match/)).toBeInTheDocument());
  },
};

export const LightTheme: Story = { ...GroupedByStandard };
export const DarkTheme: Story = { ...GroupedByStandard, globals: { theme: "dark" } };

/** A standard name that wraps over several lines never moves the organisation: its cells share one left edge. */
export const OrganisationColumnAlignsWithLongNames: Story = {
  args: { frame: { tabs: undefined, contentProps: undefined, orgFilter: undefined, orgs: [ORG, OTHER_ORG], showOrg: true } },
  decorators: [withRouter("/standards/by-standard")],
  beforeEach: () => {
    const longName = "Information security management systems requirements for the operation of a very large and widely distributed organisation ".repeat(3);
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.startsWith(`/api/v1/orgs/${ORG_ID}/`) && path.includes("/project-compliance")) {
        return [{ ...STATUS_ROWS[0], standard_name: longName }];
      }
      if (path.startsWith("/api/v1/orgs/org-2/") && path.includes("/project-compliance")) {
        return [{ ...STATUS_ROWS[0], project_compliance_id: "pc-9", standard_id: "std-9", standard_reference: "SOC-2", standard_name: "SOC 2", project_id: "proj-9" }];
      }
      throw new Error(`unmocked GET: ${path}`);
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = within(await canvas.findByRole("table"));
    const acme = table.getByRole("cell", { name: "Acme" });
    const globex = table.getByRole("cell", { name: "Globex" });
    await expect(Math.round(acme.getBoundingClientRect().left)).toBe(Math.round(globex.getBoundingClientRect().left));
    // The expanded row spans every column, including Organisation.
    await userEvent.click(table.getByRole("button", { name: /Expand projects for ISO-27001/ }));
    const header = table.getAllByRole("columnheader");
    const spanning = canvasElement.querySelector("td[colspan]") as HTMLElement;
    await expect(Number(spanning.getAttribute("colspan"))).toBe(header.length);
  },
};

/** A Compliance Manager assigns a standard version to a project that has none, through the organisation route. */
export const AssignsAStandardOnAProjectsBehalf: Story = {
  decorators: [withRouter(DEFAULT_PATH)],
  beforeEach: () => {
    mockApis(STATUS_ROWS);
    spyOn(api, "post").mockResolvedValue({});
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Assign standard" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Assign compliance standard" }));
    await userEvent.selectOptions(await dialog.findByLabelText("Project"), "proj-3");
    await userEvent.selectOptions(await dialog.findByLabelText("Standard"), "std-1");
    await expect(await dialog.findByLabelText("Standard version")).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Assign" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      `/api/v1/orgs/${ORG_ID}/modules/compliance/projects/proj-3/project-compliance`,
      { standard_id: "std-1", standard_version_id: "ver-9", target_compliance_date: null },
    ));
  },
};
