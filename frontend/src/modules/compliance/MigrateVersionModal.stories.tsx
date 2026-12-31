import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { withToast } from "../../testing/storybook-helpers";
import { MigrateVersionModal } from "./MigrateVersionModal";
import type {
  ComplianceRequirementSummary, ComplianceStandardVersion, ProjectCompliance, ProjectComplianceMigrationResult, StandardVersionDiff,
} from "./types";

const ORG_ID = "org-1";
const PROJECT_ID = "proj-1";
const STANDARD_ID = "std-1";
const ORG_BASE = `/api/v1/orgs/${ORG_ID}/modules/compliance`;
const MIGRATE_PATH = `/api/v1/projects/${PROJECT_ID}/modules/compliance/project-compliance/pc-1/migrate-version`;

function version(id: string, label: string, number: number, status: ComplianceStandardVersion["status"] = "active"): ComplianceStandardVersion {
  return {
    id, standard_id: STANDARD_ID, version_number: number, version_label: label, status, effective_date: null, change_note: "", summary: "",
    created_by: "user-1", published_at: null, published_by: null, retired_at: null, retired_by: null,
    created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z",
  };
}

const VERSIONS = [version("ver-1", "v1.0", 1), version("ver-2", "v2.0", 2), version("ver-3", "v3.0 draft", 3, "draft")];

const ASSIGNMENT: ProjectCompliance = {
  id: "pc-1", project_id: PROJECT_ID, standard_version_id: "ver-1", assigned_at: "2026-01-01T00:00:00Z", assigned_by: "user-1",
  target_compliance_date: null, is_archived: false, archived_at: null, archived_by: null,
  created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z",
};

function summary(id: string, name: string): ComplianceRequirementSummary {
  return { id, standard_version_id: "ver-2", reference: null, name };
}

const DIFF: StandardVersionDiff = {
  old_version_id: "ver-1", new_version_id: "ver-2",
  added: [{ requirement: summary("req-new", "Vendor risk assessment") }],
  removed: [], modified: [],
  replaced: [
    { old_requirement: summary("req-old", "Screening"), new_requirement: summary("req-new-2", "Background verification"),
      mapping_id: "map-1", relationship_type_id: "mt-1", implies_equivalence: true },
    { old_requirement: summary("req-old-2", "Induction"), new_requirement: summary("req-new-3", "Onboarding"),
      mapping_id: "map-2", relationship_type_id: "mt-2", implies_equivalence: false },
  ],
  re_mapped: [],
};

const RESULT: ProjectComplianceMigrationResult = {
  new_project_compliance: { ...ASSIGNMENT, id: "pc-2", standard_version_id: "ver-2" },
  previous_project_compliance_id: "pc-1", previous_standard_version_id: "ver-1", new_standard_version_id: "ver-2",
  total_requirements: 4, carried_forward_count: 1, requires_reassessment_count: 3, added_count: 1, modified_count: 0, replaced_count: 2,
  requirement_impacts: [],
};

function mockApis(versions = VERSIONS) {
  spyOn(api, "get").mockImplementation(async (path: string) => (path.includes("/diff/") ? DIFF : versions));
  spyOn(api, "post").mockResolvedValue(RESULT);
}

const meta: Meta<typeof MigrateVersionModal> = {
  title: "Modules/Compliance/MigrateVersionModal",
  component: MigrateVersionModal,
  decorators: [withToast()],
  args: { orgId: ORG_ID, projectId: PROJECT_ID, standardId: STANDARD_ID, assignment: ASSIGNMENT, onClose: fn(), onMigrated: fn() },
};
export default meta;

type Story = StoryObj<typeof MigrateVersionModal>;

/** Only a newer published version is offered, and its diff is shown before anything is migrated. */
export const PreviewsTheDiffBeforeMigrating: Story = {
  beforeEach: () => mockApis(),
  play: async () => {
    const body = within(document.body);
    const dialog = await body.findByRole("dialog", { name: "Migrate to a newer version" });
    const picker = await within(dialog).findByLabelText("Migrate to version");
    await expect(within(picker).getAllByRole("option").map((o) => o.textContent)).toEqual(["v2.0"]);
    await within(dialog).findByText("Added (1)");
    await expect(within(dialog).getByText("Replaced (2)")).toBeInTheDocument();
    await expect(api.post).not.toHaveBeenCalled();
    await waitFor(() => expect(api.get).toHaveBeenCalledWith(`${ORG_BASE}/standards/${STANDARD_ID}/versions/ver-1/diff/ver-2`));
  },
};

/** Only a replaced requirement whose mapping states equivalence offers carry-forward, and the choice is sent. */
export const ConfirmsACarryForwardAndMigrates: Story = {
  beforeEach: () => mockApis(),
  play: async ({ args }) => {
    const body = within(document.body);
    const dialog = await body.findByRole("dialog", { name: "Migrate to a newer version" });
    await within(dialog).findByText("Replaced (2)");
    await expect(within(dialog).getAllByRole("checkbox")).toHaveLength(1);
    await userEvent.click(within(dialog).getByRole("checkbox", { name: /Carry forward the assessment of Screening/ }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Migrate" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(MIGRATE_PATH, {
      new_standard_version_id: "ver-2", confirmed_replacement_requirement_ids: ["req-new-2"],
    }));
    await waitFor(() => expect(args.onMigrated).toHaveBeenCalledWith(RESULT));
  },
};

export const NoNewerVersion: Story = {
  beforeEach: () => mockApis([VERSIONS[0], VERSIONS[2]]),
  play: async () => {
    const dialog = await within(document.body).findByRole("dialog", { name: "Migrate to a newer version" });
    await within(dialog).findByText("There is no newer published version of this standard to migrate to.");
    await expect(within(dialog).getByRole("button", { name: "Migrate" })).toBeDisabled();
  },
};

export const LightTheme: Story = { ...PreviewsTheDiffBeforeMigrating };
export const DarkTheme: Story = { ...PreviewsTheDiffBeforeMigrating, globals: { theme: "dark" } };
