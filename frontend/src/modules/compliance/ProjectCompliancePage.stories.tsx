import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { localToday } from "../../utils/localDate";
import { DESKTOP_CONTENT_WIDTH, expectNameReadable } from "../../testing/listTitle";
import { expectHeaderSorts } from "../../testing/sortHelpers";
import { expectTilesShowTheRows } from "../../testing/tileView";
import type { OrgUser, Project } from "../../api/types";
import { buildProject, buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { ProjectCompliancePage } from "./ProjectCompliancePage";
import type { ComplianceStandard, ComplianceStandardVersion, ListedProjectCompliance, ProjectComplianceStatus } from "./types";

const PROJECT_ID = "proj-1";
const ORG_ID = "org-1";

function project(): Project {
  return buildProject({ id: PROJECT_ID, organization_id: ORG_ID, name: "Atlas Platform" });
}

function assignment(overrides: Partial<ListedProjectCompliance> = {}): ListedProjectCompliance {
  return {
    id: "pc-1", project_id: PROJECT_ID, standard_version_id: "ver-1",
    assigned_at: "2026-01-01T00:00:00Z", assigned_by: "user-1", target_compliance_date: "2026-12-31",
    is_archived: false, archived_at: null, archived_by: null,
    standard_id: "std-1", standard_reference: "ISO-27001", standard_name: "ISO 27001", version_label: "v1.0",
    created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z", ...overrides,
  };
}

function status(overrides: Partial<ProjectComplianceStatus> = {}): ProjectComplianceStatus {
  return {
    project_compliance_id: "pc-1", project_id: PROJECT_ID, project_name: "Demo Project", standard_id: "std-1",
    standard_reference: "ISO-27001", standard_name: "ISO 27001", standard_version_id: "ver-1", version_label: "v1.0",
    target_compliance_date: "2026-12-31", assigned_at: "2026-01-01T00:00:00Z",
    total_requirements: 10, applicable_count: 9, not_applicable_count: 1,
    counts_by_status: { compliant: 7, in_progress: 1, non_compliant: 1 },
    compliance_percentage: 77.8, has_non_compliant: true, not_yet_assessed: false,
    overall_compliance_state: "non_compliant", overall_approval_state: "assessed", ...overrides,
  };
}

/**
 * `ProjectCompliancePage` is the route component the Tier A mechanism mounts for the Compliance module (`modules/registry.ts`).
 * These stories exercise the top-level Standards list and the "Assign standard" flow; the drill-in into
 * `ProjectComplianceDetail` is covered in its own story file, with nested fetches resolving empty so it settles, as in
 * `StandardVersionsSection.stories.tsx`.
 */
function mockApis(overrides: {
  assignments?: ListedProjectCompliance[];
  statuses?: ProjectComplianceStatus[];
  standards?: ComplianceStandard[];
  versions?: ComplianceStandardVersion[];
} = {}) {
  const assignments = overrides.assignments ?? [assignment()];
  const statuses = overrides.statuses ?? [status()];
  const standards = overrides.standards ?? [
    { id: "std-1", organization_id: ORG_ID, reference: "ISO-27001", name: "ISO 27001", description: "", issuing_organisation: null, owner: { type: "user", id: "user-1", label: "Demo User", member_count: null, exists: true }, creator_id: "user-1", is_withdrawn: false, withdrawn_at: null, withdrawn_by: null, applicability_default: "opt_in" as const, created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z" },
  ];
  const versions = overrides.versions ?? [
    { id: "ver-2", standard_id: "std-1", version_number: 2, version_label: "v2.0", status: "active", effective_date: null, change_note: "", created_by: "user-1", published_at: "2026-01-01T00:00:00Z", published_by: "user-1", retired_at: null, retired_by: null, created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z" },
  ];

  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path === `/api/v1/projects/${PROJECT_ID}`) return project();
    if (path === `/api/v1/orgs/${ORG_ID}/users`) return [] as OrgUser[];
    if (path.includes("/project-compliance")) return assignments;
    if (path.endsWith("/status")) return statuses;
    if (path.endsWith("/non-compliant-requirements")) return [];
    if (path.endsWith("/pending-approvals")) return [];
    if (path.endsWith("/reviews-due")) return [];
    if (path.endsWith("/evidence")) return [];
    if (path.includes("/standards?")) return standards;
    if (path.includes("/versions")) return versions;
    if (path.includes("/requirements")) return [];
    throw new Error(`unmocked GET: ${path}`);
  });
  spyOn(api, "post").mockImplementation(async (path: string, body?: unknown) => {
    if (path.endsWith("/project-compliance")) {
      const payload = body as { standard_id: string; standard_version_id: string; target_compliance_date: string | null };
      return assignment({ id: "pc-new", standard_version_id: payload.standard_version_id, target_compliance_date: payload.target_compliance_date });
    }
    throw new Error(`unmocked POST: ${path}`);
  });
}

const meta: Meta<typeof ProjectCompliancePage> = {
  title: "Modules/Compliance/ProjectCompliancePage",
  component: ProjectCompliancePage,
  decorators: [withStatefulAuth(buildUser({ id: "user-1" })), withToast(), withRouter(`/projects/${PROJECT_ID}/modules/compliance`, "/projects/:projectId/modules/compliance")],
};
export default meta;

type Story = StoryObj<typeof ProjectCompliancePage>;

export const ListsAssignedStandards: Story = {
  beforeEach: () => mockApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText(/ISO-27001/)).toBeInTheDocument());
    await expect(canvas.getByText(/77.8%/)).toBeInTheDocument();
  },
};

/** Every column is shown by default; the column chooser hides Version and the reset shows it again. */
export const ColumnChooserHidesAnOptionalColumn: Story = {
  beforeEach: () => mockApis(),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = await canvas.findByRole("table", { name: "Compliance standards assigned to this project" });
    for (const name of ["Standard", "Version", "Compliance", "Non-compliant", "Target date"]) {
      await expect(within(table).getByRole("columnheader", { name })).toBeInTheDocument();
    }
    await userEvent.click(canvas.getByRole("button", { name: "Choose columns" }));
    const dialog = await screen.findByRole("dialog", { name: "Columns" });
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "Version" }));
    await expect(within(table).queryByRole("columnheader", { name: "Version" })).not.toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Show the default columns" }));
    await expect(within(table).getByRole("columnheader", { name: "Version" })).toBeInTheDocument();
  },
};

// A standard attached but never assessed must render "Unknown" in
// the Non-compliant column, never "No" (which would read as confirmed clean).
export const ListsUnassessedStandard: Story = {
  beforeEach: () =>
    mockApis({
      statuses: [
        status({
          has_non_compliant: false, not_yet_assessed: true, overall_compliance_state: "in_progress",
          compliance_percentage: 0, applicable_count: 9, counts_by_status: { not_started: 9 },
        }),
      ],
    }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Unknown")).toBeInTheDocument());
    expect(canvas.queryByText("No")).not.toBeInTheDocument();
  },
};

export const NoAssignmentsYet: Story = {
  beforeEach: () => mockApis({ assignments: [], statuses: [] }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("No compliance standards assigned to this project yet.")).toBeInTheDocument());
  },
};

export const AssignStandardFlow: Story = {
  beforeEach: () => mockApis({ assignments: [], statuses: [] }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await waitFor(() => expect(canvas.getByText("No compliance standards assigned to this project yet.")).toBeInTheDocument());

    await userEvent.click(canvas.getByRole("button", { name: "Assign standard" }));
    const dialog = within(await body.findByRole("dialog", { name: "Assign compliance standard" }));
    await userEvent.selectOptions(await dialog.findByLabelText("Standard"), "std-1");
    await dialog.findByLabelText("Standard version");
    await userEvent.click(dialog.getByRole("button", { name: "Assign" }));

    // The default assignment path is now the project-scoped
    // endpoint (usable by a plain Project Manager), not the org-scoped
    // Compliance-Manager-only one.
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      `/api/v1/projects/${PROJECT_ID}/modules/compliance/project-compliance`,
      { standard_id: "std-1", standard_version_id: "ver-2", target_compliance_date: null }
    ));
  },
};

/** The Standards tab's report download is the shared `ReportExportButton`: one "Export" trigger opening a PDF/CSV `Popover`. */
export const DownloadReport: Story = {
  beforeEach: () => {
    mockApis();
    spyOn(api, "getForBlob").mockResolvedValue(new Blob(["pdf"], { type: "application/pdf" }));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText(/ISO-27001/)).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "Export" }));
    const menu = within(document.body).getByRole("dialog", { name: "Export" });
    await userEvent.click(within(menu).getByRole("menuitem", { name: "Download PDF report" }));
    await waitFor(() => expect(api.getForBlob).toHaveBeenCalledWith(
      `/api/v1/projects/${PROJECT_ID}/modules/compliance/reports?format=pdf`
    ));
  },
};

export const LightTheme: Story = { ...ListsAssignedStandards };
export const DarkTheme: Story = { ...ListsAssignedStandards, globals: { theme: "dark" } };

/** The Standard and Compliance headers order the assigned standards; a standard with no status sorts last. */
export const HeadersSortTheAssignedStandards: Story = {
  beforeEach: () =>
    mockApis({
      assignments: [assignment(), assignment({ id: "pc-2", standard_reference: "SOC-2", standard_name: "SOC 2" })],
      statuses: [
        status(),
        status({ project_compliance_id: "pc-2", standard_reference: "SOC-2", standard_name: "SOC 2", compliance_percentage: 40, applicable_count: 5 }),
      ],
    }),
  play: async ({ canvasElement }) => {
    const table = await within(canvasElement).findByRole("table", { name: "Compliance standards assigned to this project" });
    await expectHeaderSorts(table, "Compliance", ["40.0% (5 applicable)", "77.8% (9 applicable)"]);
    await expectHeaderSorts(table, "Standard", ["ISO-27001 — ISO 27001", "SOC-2 — SOC 2"]);
  },
};
/** A calendar date this many days from the viewer's own today. */
function dayFromToday(days: number): string {
  const now = new Date();
  return localToday(new Date(now.getFullYear(), now.getMonth(), now.getDate() + days));
}

/** Four standards that differ in state, version and target date, and an archived one the status list does not hold. */
function mockAssortment() {
  const row = (id: string, reference: string, version: string, target: string | null, over: Partial<ProjectComplianceStatus>) => ({
    listed: assignment({ id, standard_id: `std-${id}`, standard_reference: reference, standard_name: `${reference} name`, version_label: version, target_compliance_date: target }),
    computed: status({ project_compliance_id: id, standard_id: `std-${id}`, standard_reference: reference, standard_name: `${reference} name`, version_label: version, target_compliance_date: target, ...over }),
  });
  const active = [
    row("a", "ALPHA", "2022", dayFromToday(-1), {}),
    row("b", "BRAVO", "2013", dayFromToday(-1), { overall_compliance_state: "compliant", has_non_compliant: false, compliance_percentage: 100 }),
    row("c", "CHARLIE", "2022", dayFromToday(30), { overall_compliance_state: "in_progress", has_non_compliant: false, not_yet_assessed: true, compliance_percentage: 0 }),
    row("d", "DELTA", "2022", null, { overall_compliance_state: "in_progress", has_non_compliant: false, compliance_percentage: 50 }),
  ];
  mockApis({
    assignments: [
      ...active.map((entry) => entry.listed),
      assignment({ id: "e", standard_id: "std-e", standard_reference: "ECHO", standard_name: "ECHO name", version_label: "2001", is_archived: true, archived_at: "2026-02-01T00:00:00Z", archived_by: "user-1" }),
    ],
    statuses: active.map((entry) => entry.computed),
  });
}

const TABLE = "Compliance standards assigned to this project";

/** Asserts the references of the rows shown, in order. */
async function expectShown(canvasElement: HTMLElement, references: string[]) {
  await waitFor(() => {
    const table = within(canvasElement).getByRole("table", { name: TABLE });
    const names = [...table.querySelectorAll("tbody tr td:first-child")].map((cell) => cell.textContent?.split(" ")[0]);
    expect(names).toEqual(references);
  });
}

/** Each filter narrows the list alone; a compliant standard past its date is not overdue, and today plus 30 days is "soon". */
export const FiltersNarrowTheStandards: Story = {
  beforeEach: mockAssortment,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: TABLE });
    await expectShown(canvasElement, ["ALPHA", "BRAVO", "CHARLIE", "DELTA"]);

    const cases: [string, string, string[]][] = [
      ["Compliance", "Non-compliant", ["ALPHA"]],
      ["Compliance", "Not assessed", ["CHARLIE"]],
      ["Compliance", "In progress", ["DELTA"]],
      ["Standard version", "2013", ["BRAVO"]],
      ["Target date", "Overdue", ["ALPHA"]],
      ["Target date", "Due within 30 days", ["CHARLIE"]],
      ["Target date", "No target date", ["DELTA"]],
    ];
    for (const [filter, choice, expected] of cases) {
      const field = canvas.getByRole("combobox", { name: filter });
      await userEvent.selectOptions(field, choice);
      await expectShown(canvasElement, expected);
      await userEvent.selectOptions(field, "");
    }
    await userEvent.type(canvas.getByRole("textbox", { name: "Search standards" }), "brav");
    await expectShown(canvasElement, ["BRAVO"]);
    await userEvent.clear(canvas.getByRole("textbox", { name: "Search standards" }));
    await userEvent.type(canvas.getByRole("textbox", { name: "Search standards" }), "nothing");
    await expect(await canvas.findByText("No assigned standards match these filters.")).toBeInTheDocument();
  },
};

/** An archived assignment is left out until asked for, and is then named although it has no status. */
export const ShowArchivedNamesTheArchivedStandard: Story = {
  beforeEach: mockAssortment,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: TABLE });
    await expect(canvas.queryByText(/ECHO/)).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("checkbox", { name: "Show archived" }));
    const row = await canvas.findByRole("row", { name: /ECHO — ECHO name/ });
    await expect(within(row).getByText("Archived")).toBeInTheDocument();
  },
};

export const TilesShowTheStandards: Story = {
  beforeEach: mockAssortment,
  play: async ({ canvasElement }) => expectTilesShowTheRows(canvasElement, TABLE),
};

/** On a desktop window the standard's column keeps its floor width, so a long name is read over a few lines. */
export const LongNameStaysReadable: Story = {
  decorators: [(Story) => <div style={{ width: DESKTOP_CONTENT_WIDTH }}><Story /></div>],
  beforeEach: () => mockApis(),
  play: async ({ canvasElement }) => {
    await expectNameReadable(await within(canvasElement).findByRole("table", { name: TABLE }), "Standard");
  },
};
