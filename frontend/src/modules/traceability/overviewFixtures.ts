/**
 * Module: modules/traceability/overviewFixtures
 *
 * Data the stories of the governance starting page and the profile panel share: a project with one Enforced profile that
 * locks part of its approval policy, a rule of its own and the lifecycle left to the project.
 *
 * A builder returns its own copy of every nested object, so a story that changes a value leaves the other stories alone.
 */
import type { GovernanceOverview, OverviewChangers, OverviewRow, ProjectProfileView } from "./types";

export const OVERVIEW_PROJECT_ID = "project-1";

export const OVERVIEW_URL = `/api/v1/projects/${OVERVIEW_PROJECT_ID}/modules/traceability/governance-overview`;
export const PROFILE_URL = (profileId: string) => `/api/v1/projects/${OVERVIEW_PROJECT_ID}/modules/traceability/profiles/${profileId}/in-project`;

export const PROJECT_CHANGERS: OverviewChangers = { right: "Manage project governance", names: ["Ana Ruiz", "Ben Hale"], more: 3, complete: true, names_hidden: false };
/** The project right as a member who may not see member roles reads it. */
export const HIDDEN_CHANGERS: OverviewChangers = { right: "Manage project governance", names: [], more: 0, complete: true, names_hidden: true };
export const ORGANISATION_CHANGERS: OverviewChangers = { right: "Manage organisation governance", names: ["Cara Doyle"], more: 0, complete: true, names_hidden: false };

const DEFAULT_SOURCE = [{ kind: "default" as const, name: null, profile_id: null, enforced: false }];

function row(key: string, name: string, area: OverviewRow["area"], summary: string, extra: Partial<OverviewRow> = {}): OverviewRow {
  return { key, name, area, summary, sources: DEFAULT_SOURCE, locked_by: [], changers: PROJECT_CHANGERS, can_change: true, ...extra };
}

const REGULATED = { kind: "profile" as const, name: "Regulated delivery", profile_id: "profile-1", enforced: true };

export function buildOverview(overrides: Partial<GovernanceOverview> = {}): GovernanceOverview {
  return structuredClone({
    rows: [
      row("governance-profiles", "Profiles", "profiles", "1 profile apply (1 Enforced); 1 offered and not in use.", { sources: [REGULATED] }),
      row("governance-own-profiles", "Own profiles", "profiles", "This project defines no profile of its own.", { sources: [{ kind: "project", name: null, profile_id: null, enforced: false }] }),
      row("governance-approval", "Approval policy", "policies", "1 of 14 record types have approvers set; 1 limited to the named approvers.", {
        sources: [REGULATED, { kind: "project", name: null, profile_id: null, enforced: false }], locked_by: ["Regulated delivery"],
      }),
      row("governance-review", "Review policy", "policies", "No review interval, reminder lead or default owner is set."),
      row("governance-link-review", "Link review policy", "policies", "No link review rule is set."),
      row("governance-baseline", "Baseline policy", "policies", "No baseline check or required field is set."),
      row("governance-configuration", "Configuration requirements", "policies", "1 requirement apply.", {
        sources: [{ kind: "profile", name: "Audit ready", profile_id: "profile-2", enforced: false }],
      }),
      row("governance-health", "Health", "policies", "Computed when the page is opened.", { sources: [{ kind: "organisation", name: null, profile_id: null, enforced: false }] }),
      row("traceability-rules", "Traceability rules", "traceability", "2 rules apply.", {
        sources: [{ kind: "ancestor", name: "Programme Atlas", profile_id: null, enforced: false }],
      }),
      row("traceability-matrices", "Traceability matrices", "traceability", "1 matrix offered."),
      row("lifecycles", "Lifecycles", "lifecycle", "No profile requires a state, a stale limit or a stage workflow; optional states are chosen by the project."),
      row("end-reasons", "End reasons", "lifecycle", "7 reasons offered.", { sources: [{ kind: "organisation", name: null, profile_id: null, enforced: false }], changers: { ...PROJECT_CHANGERS, right: "Manage project settings" } }),
    ],
    locked_settings: [{ key: "workflow_capture:content_rule", name: "Workflow content rule", sources: ["Regulated delivery"], required: "Approved workflows only" }],
    organisation_changers: ORGANISATION_CHANGERS,
    ...overrides,
  });
}

export function buildProfileView(overrides: Partial<ProjectProfileView> = {}): ProjectProfileView {
  return structuredClone({
    id: "profile-1", organization_id: "org-1", name: "Regulated delivery", description: "Every project that ships to a regulated customer.",
    mode: "enforced", outcome: "enforced", owner_project_id: null, owner_project_name: null,
    required_groups: [{ name: "Safety", defined: false, roles: ["Stakeholder"] }],
    settings: [
      { key: "traceability:approval", name: "Approval policy", count: 1, row_key: "governance-approval" },
      { key: "traceability:traceability_rules", name: "Traceability rules", count: 3, row_key: "traceability-rules" },
    ],
    changers: ORGANISATION_CHANGERS, can_open: false,
    ...overrides,
  });
}
