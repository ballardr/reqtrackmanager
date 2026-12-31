import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildRecordColumns } from "../../testing/recordTablesFixtures";
import { withRouter, withToast } from "../../testing/storybook-helpers";
import { ProjectComplianceDetail } from "./ProjectComplianceDetail";
import type { ProjectCompliance, ProjectComplianceStatus } from "./types";
import { openListMenu, chooseExport } from "../../testing/listActionsMenu";

const PROJECT_ID = "proj-1";
const ORG_ID = "org-1";

function assignment(overrides: Partial<ProjectCompliance> = {}): ProjectCompliance {
  return {
    id: "pc-1", project_id: PROJECT_ID, standard_version_id: "ver-1",
    assigned_at: "2026-01-01T00:00:00Z", assigned_by: "user-1", target_compliance_date: "2026-12-31",
    is_archived: false, archived_at: null, archived_by: null,
    created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z", ...overrides,
  };
}

function version(number: number) {
  return {
    id: `ver-${number}`, standard_id: "std-1", version_number: number, version_label: `v${number}.0`, status: "active", effective_date: null,
    change_note: "", summary: "", created_by: "u1", published_at: "2026-01-01T00:00:00Z", published_by: "u1", retired_at: null, retired_by: null,
    created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z",
  };
}

function status(overrides: Partial<ProjectComplianceStatus> = {}): ProjectComplianceStatus {
  return {
    project_compliance_id: "pc-1", project_id: PROJECT_ID, project_name: "Demo Project", standard_id: "std-1",
    standard_reference: "ISO-27001", standard_name: "ISO 27001", standard_version_id: "ver-1", version_label: "v1.0",
    target_compliance_date: "2026-12-31", assigned_at: "2026-01-01T00:00:00Z",
    total_requirements: 3, applicable_count: 3, not_applicable_count: 0,
    counts_by_status: { compliant: 2, in_progress: 1 },
    compliance_percentage: 66.7, has_non_compliant: false, not_yet_assessed: false,
    overall_compliance_state: "in_progress", overall_approval_state: "needs_assessment", ...overrides,
  };
}

/**
 * `ProjectComplianceDetail` renders `ApplicabilityTree` and `ReviewsPanel` under its header and status summary. Every nested
 * fetch (requirement tree, assessments, reviews) resolves empty here so the drill-in settles without duplicating
 * `ApplicabilityTree.stories.tsx`, as `StandardVersionsSection.stories.tsx` does for its `VersionWorkspace` drill-in.
 */
function mockApis() {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/records/project_compliance_requirement/columns")) return buildRecordColumns({ label: "Compliance assessments", importable: false, can_import: false, not_importable_reason: "Assess it on its page." });
    if (path.endsWith("/records/compliance_required_action_assessment/columns")) return buildRecordColumns({ label: "Required action assessments", importable: false, can_import: false, not_importable_reason: "Complete it on its page." });
    if (path.includes("/standards?")) return [{ id: "std-1", organization_id: ORG_ID, reference: "ISO-27001", name: "ISO 27001", description: "", issuing_organisation: null, owner: { type: "user", id: "u1", label: "Demo User", member_count: null, exists: true }, creator_id: "u1", is_withdrawn: false, withdrawn_at: null, withdrawn_by: null, created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z" }];
    if (path.includes("/diff/")) return { old_version_id: "ver-1", new_version_id: "ver-2", added: [], removed: [], modified: [], replaced: [], re_mapped: [] };
    if (path.includes("/versions")) return [version(1), version(2)];
    if (path.includes("/requirements")) return [];
    if (path.endsWith("/reviews")) return [];
    return [];
  });
  spyOn(api, "post").mockImplementation(async () => assignment({ is_archived: true, archived_at: "2026-02-01T00:00:00Z", archived_by: "user-1" }));
}

const meta: Meta<typeof ProjectComplianceDetail> = {
  title: "Modules/Compliance/ProjectComplianceDetail",
  component: ProjectComplianceDetail,
  decorators: [withToast(), withRouter("/")],
};
export default meta;

type Story = StoryObj<typeof ProjectComplianceDetail>;

export const ActiveAssignment: Story = {
  beforeEach: () => mockApis(),
  args: {
    orgId: ORG_ID, projectId: PROJECT_ID, assignment: assignment(), status: status(), orgUsers: [],
    onBack: () => {}, onArchiveToggled: () => {}, onMigrated: () => {},
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText(/ISO-27001/)).toBeInTheDocument();
    await expect(canvas.getByText(/66.7%/)).toBeInTheDocument();
  },
};

export const ArchivedAssignment: Story = {
  beforeEach: () => mockApis(),
  args: {
    orgId: ORG_ID, projectId: PROJECT_ID,
    assignment: assignment({ is_archived: true, archived_at: "2026-02-01T00:00:00Z", archived_by: "user-1" }),
    status: null, orgUsers: [], onBack: () => {}, onArchiveToggled: () => {}, onMigrated: () => {},
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText(/archived/i)).toBeInTheDocument());
  },
};

export const ArchiveFlow: Story = {
  beforeEach: () => mockApis(),
  args: {
    orgId: ORG_ID, projectId: PROJECT_ID, assignment: assignment(), status: status(), orgUsers: [],
    onBack: () => {}, onArchiveToggled: () => {}, onMigrated: () => {},
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.click(canvas.getByRole("button", { name: "Compliance assignment actions" }));
    await userEvent.click(body.getByRole("menuitem", { name: "Archive" }));
    const confirmDialog = await waitFor(() => body.getByRole("dialog"));
    await userEvent.click(within(confirmDialog).getByRole("button", { name: "Archive" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      `/api/v1/orgs/${ORG_ID}/modules/compliance/projects/${PROJECT_ID}/project-compliance/pc-1/archive`
    ));
  },
};

/** The header menu offers the migration while the assignment is active, and its dialog opens on the chosen assignment. */
export const MigrateOpensFromTheMenu: Story = {
  beforeEach: () => mockApis(),
  args: {
    orgId: ORG_ID, projectId: PROJECT_ID, assignment: assignment(), status: status(), orgUsers: [],
    onBack: () => {}, onArchiveToggled: () => {}, onMigrated: () => {},
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.click(canvas.getByRole("button", { name: "Compliance assignment actions" }));
    await userEvent.click(await body.findByRole("menuitem", { name: "Migrate to a newer version" }));
    const dialog = await body.findByRole("dialog", { name: "Migrate to a newer version" });
    await within(dialog).findByLabelText("Migrate to version");
    await within(dialog).findByText("Added (0)");
  },
};

/** An archived assignment is history and is not migrated. */
export const ArchivedAssignmentCannotMigrate: Story = {
  beforeEach: () => mockApis(),
  args: {
    orgId: ORG_ID, projectId: PROJECT_ID,
    assignment: assignment({ is_archived: true, archived_at: "2026-02-01T00:00:00Z", archived_by: "user-1" }),
    status: status(), orgUsers: [], onBack: () => {}, onArchiveToggled: () => {}, onMigrated: () => {},
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const body = within(document.body);
    await userEvent.click(canvas.getByRole("button", { name: "Compliance assignment actions" }));
    await body.findByRole("menuitem", { name: "Unarchive" });
    await expect(body.queryByRole("menuitem", { name: "Migrate to a newer version" })).not.toBeInTheDocument();
  },
};

export const NonCompliantAssignment: Story = {
  beforeEach: () => mockApis(),
  args: {
    orgId: ORG_ID, projectId: PROJECT_ID,
    assignment: assignment(),
    status: status({ has_non_compliant: true, not_yet_assessed: false, overall_compliance_state: "non_compliant" }),
    orgUsers: [], onBack: () => {}, onArchiveToggled: () => {}, onMigrated: () => {},
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Contains non-compliant requirements")).toBeInTheDocument();
    expect(canvas.queryByText("Not yet assessed")).not.toBeInTheDocument();
  },
};

// A standard attached but never assessed must never render the
// same as "assessed and found compliant" — see `types.ts::complianceRiskLabel`.
export const NotYetAssessedAssignment: Story = {
  beforeEach: () => mockApis(),
  args: {
    orgId: ORG_ID, projectId: PROJECT_ID,
    assignment: assignment(),
    status: status({
      has_non_compliant: false, not_yet_assessed: true, overall_compliance_state: "in_progress",
      compliance_percentage: 0, counts_by_status: { not_started: 3 },
    }),
    orgUsers: [], onBack: () => {}, onArchiveToggled: () => {}, onMigrated: () => {},
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Not yet assessed")).toBeInTheDocument();
    expect(canvas.queryByText("Contains non-compliant requirements")).not.toBeInTheDocument();
  },
};

/** The assignment's assessments and required actions each export, narrowed to this assignment. */
export const AssessmentsAndRequiredActionsExportForThisAssignment: Story = {
  beforeEach: () => {
    mockApis();
    spyOn(api, "getForBlob").mockResolvedValue(new Blob(["code\n"], { type: "text/csv" }));
  },
  args: {
    orgId: ORG_ID, projectId: PROJECT_ID, assignment: assignment(), status: status(), orgUsers: [],
    onBack: () => {}, onArchiveToggled: () => {}, onMigrated: () => {},
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await chooseExport(canvas, "CSV", "Assessments");
    await waitFor(() => expect(api.getForBlob).toHaveBeenCalledWith(
      `/api/v1/projects/${PROJECT_ID}/records/project_compliance_requirement/export?assignment=pc-1`
    ));
    // Both kinds share one menu, each under its own heading, and neither offers an import.
    const menu = await openListMenu(canvas);
    await expect(menu.getByText("Required actions")).toBeInTheDocument();
    await expect(menu.queryByRole("menuitem", { name: "Import from CSV" })).not.toBeInTheDocument();
  },
};

export const LightTheme: Story = { ...ActiveAssignment };
export const DarkTheme: Story = { ...ActiveAssignment, globals: { theme: "dark" } };
