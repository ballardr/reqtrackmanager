/**
 * Module: modules/decisions/comparisons/fixtures
 *
 * The records the stories of the options comparison screens share: a comparison with two options and two criteria, its result,
 * its versions, the type list and the settings, and one mock of the calls a page makes.
 *
 * External dependencies: `storybook/test`.
 */
import { spyOn } from "storybook/test";

import { api } from "../../../api/client";
import type { ProjectLifecycle } from "../../../api/lifecycles";
import type { ModuleRoleLink } from "../../../api/moduleRoleLinks";
import type { Principal } from "../../../api/types";
import { buildGraph } from "../../../testing/artefactLinksFixtures";
import { buildProjectLifecycles } from "../../../testing/lifecycleFixtures";
import { buildRecordColumns } from "../../../testing/recordTablesFixtures";
import { buildEndState, buildProject } from "../../../testing/storybook-helpers";
import { DECISION_TYPES } from "../decisionTypeFixtures";
import type {
  Comparison, ComparisonSettings, ComparisonTypeEntry, ComparisonVersion, ComparisonVersionRow, ConclusionCheck, Criteria, Criterion,
  OrgComparisonSettings, Ranking, SupportingComparison, TypeTemplate,
} from "./types";

export const PROJECT_ID = "project-1";
export const COMPARISON_ID = "comparison-1";

const ALEX: Principal = { type: "user", id: "user-1", label: "Alex Morgan", member_count: null, exists: true };
const PLATFORM: Principal = { type: "org_group", id: "group-1", label: "Platform Architecture", member_count: 3, exists: true };

export function buildComparison(overrides: Partial<Comparison> = {}): Comparison {
  return {
    id: COMPARISON_ID, project_id: PROJECT_ID, unique_code: "CMP-001", title: "Choose a message broker",
    question: "Which broker carries **order events**?", comparison_type_id: "ct-1", comparison_type_name: "Solution selection",
    status: "in_progress", allowed_next_statuses: ["concluded", "abandoned"], owner: ALEX, moderator: PLATFORM, due_date: "2027-02-01",
    is_overdue: false, scale_min: 1, scale_max: 5, weighting_method: "direct", scoring_mode: "agreed", spread_threshold: "2.0000",
    scoring_opened_at: null, scoring_opened_reason: null, rescored_after_opening: false, summary: null, recommendation: null,
    recommendation_reason: null, recommended_options: [], concluded_at: null, concluded_by_id: null, concluded_by_name: null,
    approved_at: null, approved_by_id: null, approved_by_name: null, approval_comment: null, status_reason: null, creator_id: "user-1",
    is_locked: false, row_version: 3, created_at: "2027-01-10T09:00:00Z", updated_at: "2027-01-10T09:00:00Z", ...overrides,
  };
}

/** The comparison once concluded, recommending the first option. */
export function buildConcluded(overrides: Partial<Comparison> = {}): Comparison {
  return buildComparison({
    status: "concluded", allowed_next_statuses: ["approved", "in_progress", "withdrawn"], is_locked: true, row_version: 4,
    recommended_options: [{ id: "option-1", label: "Managed queue" }], recommendation: "Use the **managed queue**.",
    summary: "Operation cost separates the options.", concluded_at: "2027-01-20T09:00:00Z", concluded_by_id: "user-1",
    concluded_by_name: "Alex Morgan", ...overrides,
  });
}

export function buildCriterion(overrides: Partial<Criterion> = {}): Criterion {
  return {
    id: "criterion-1", label: "Fit with the need", description: "How completely the option solves the problem.", kind: "weighted",
    score_method: "scale", basis: "entered", weight: "3.000000", share: 75, importance_rank: null, lowest_meaning: "Solves little of it",
    highest_meaning: "Solves all of it", ...overrides,
  };
}

export function buildCriteria(overrides: Partial<Criteria> = {}): Criteria {
  return {
    row_version: 3, weighting_method: "direct", weight_problem: null,
    items: [buildCriterion(), buildCriterion({ id: "criterion-2", label: "Total cost", description: null, weight: "1.000000", share: 25 })],
    ...overrides,
  };
}

export function buildRanking(overrides: Partial<Ranking> = {}): Ranking {
  return {
    scores_withheld: false, is_provisional: false, weight_problem: null,
    options: [
      { option_id: "option-1", label: "Managed queue", is_recommended: false, state: "ranked", total: "4.2500", rank: 1 },
      { option_id: "option-2", label: "Self-hosted broker", is_recommended: false, state: "ranked", total: "3.5000", rank: 2 },
      { option_id: "option-3", label: "Shared database table", is_recommended: false, state: "ruled_out", total: null, rank: null },
    ],
    ...overrides,
  };
}

export function buildCheck(overrides: Partial<ConclusionCheck> = {}): ConclusionCheck {
  return { row_version: 3, scores_withheld: false, recommended_options: [], reason_required: false, warnings: [], ...overrides };
}

export function buildVersionRow(overrides: Partial<ComparisonVersionRow> = {}): ComparisonVersionRow {
  return {
    version_number: 1, is_current: true, option_count: 3, recommended_options: [{ id: "option-1", label: "Managed queue" }],
    concluded_at: "2027-01-20T09:00:00Z", concluded_by_id: "user-1", concluded_by_name: "Alex Morgan", approved_at: null, approved_by_id: null,
    approved_by_name: null, approval_comment: null, is_self_approved: false, ended_as: null, ended_at: null, ended_by_id: null,
    ended_by_name: null, ended_reason: null, ...overrides,
  };
}

/** A version that was returned to work. */
export const RETURNED: Partial<ComparisonVersionRow> = {
  is_current: false, ended_as: "returned", ended_at: "2027-01-22T09:00:00Z", ended_by_id: "user-2", ended_by_name: "Sam Lee",
  ended_reason: "The operation cost is out of date.",
};

export function buildVersion(overrides: Partial<ComparisonVersion> = {}): ComparisonVersion {
  return {
    ...buildVersionRow(), title: "Choose a message broker", question: "Which broker carries **order events**?",
    comparison_type_name: "Solution selection", owner: ALEX, moderator: null, scale_min: 1, scale_max: 5, weighting_method: "direct",
    scoring_mode: "agreed", summary: "Operation cost separates the options.", recommendation: "Use the managed queue.",
    recommendation_reason: null, warnings: [],
    files: [{ file_id: "file-1", filename: "quote.pdf", option_id: null }, { file_id: null, filename: "draft.pdf", option_id: null }],
    criteria: buildCriteria(), ranking: buildRanking(), ...overrides,
  };
}

export const TEMPLATE: TypeTemplate = {
  scale_min: 1, scale_max: 5, weighting_method: "direct", scoring_mode: "agreed", spread_threshold: "2",
  criteria: [
    {
      label: "Fit with the need", description: null, kind: "weighted", score_method: "scale", weight: "3", importance_rank: null,
      lowest_meaning: "Solves little of it", highest_meaning: "Solves all of it",
    },
    {
      label: "Meets the security policy", description: null, kind: "mandatory", score_method: "scale", weight: null, importance_rank: null,
      lowest_meaning: null, highest_meaning: null,
    },
  ],
};

export const COMPARISON_TYPES: ComparisonTypeEntry[] = [
  { id: "ct-1", name: "Solution selection", display_order: 0, is_enabled: true, source: "org", template: TEMPLATE, own_extras: [] },
  { id: "ct-2", name: "Tender evaluation", display_order: 1, is_enabled: true, source: "project_override", template: { ...TEMPLATE, criteria: [] }, own_extras: ["template"] },
  { id: "ct-3", name: "Tool trial", display_order: 2, is_enabled: true, source: "project_local", template: null, own_extras: [] },
];

export function buildSupporting(overrides: Partial<SupportingComparison> = {}): SupportingComparison {
  return {
    id: COMPARISON_ID, project_id: PROJECT_ID, unique_code: "CMP-001", title: "Choose a message broker", status: "concluded",
    recommendation: "Use the **managed queue**.", recommended_options: [{ id: "option-1", label: "Managed queue" }], ...overrides,
  };
}

export function buildSettings(overrides: Partial<ComparisonSettings> = {}): ComparisonSettings {
  return {
    concluded_counts_as_approved: true, concluded_counts_as_approved_source: "organization", own_concluded_counts_as_approved: null,
    inherited_concluded_counts_as_approved: true, inherited_concluded_counts_as_approved_source: "organization",
    moderation_by: "moderator", moderation_by_source: "project", own_moderation_by: "moderator",
    inherited_moderation_by: "editors", inherited_moderation_by_source: "default", ...overrides,
  };
}

export const ORG_SETTINGS: OrgComparisonSettings = {
  concluded_counts_as_approved: false, own_concluded_counts_as_approved: null, moderation_by: "editors", own_moderation_by: null,
};

export function buildRoleLink(overrides: Partial<ModuleRoleLink> = {}): ModuleRoleLink {
  return {
    module_key: "decisions", link_key: "decision_roles", name: "Decision roles also apply to options comparisons",
    description: "A Decision Owner is also a Comparison Lead, and a Decision Approver also a Comparison Approver.",
    source_label: "Decision roles", enabled: true, source: "default",
    roles: [
      { role_key: "comparison_lead", role_name: "Comparison Lead", source_role_key: "decision_owner", source_role_name: "Decision Owner" },
      { role_key: "comparison_approver", role_name: "Comparison Approver", source_role_key: "decision_approver", source_role_name: "Decision Approver" },
    ],
    ...overrides,
  };
}

/** The comparison lifecycle with Approved optional and gated. */
export function buildComparisonLifecycle(overrides: Partial<ProjectLifecycle> = {}): ProjectLifecycle {
  const state = (key: string, label: string, optional = false, gated = false) => ({ key, label, optional, gated });
  return {
    artefact_type: "options_comparison", label: "Options comparison", module_key: "decisions", module_name: "Decision Management",
    path: [state("draft", "Draft"), state("in_progress", "In progress"), state("concluded", "Concluded"), state("approved", "Approved", true, true)],
    off_path: [state("withdrawn", "Withdrawn"), state("abandoned", "Abandoned")],
    own_disabled: null, disabled: [], required: [], required_by_profiles: {}, exempt: false, source: "default",
    transitions: {
      draft: ["in_progress", "abandoned"], in_progress: ["concluded", "abandoned"], concluded: ["approved", "in_progress", "withdrawn"],
      approved: ["in_progress", "withdrawn"],
    },
    skip_transitions: {}, ...overrides,
  };
}

/** What a story's page reads; each part has an ordinary value. */
export interface ComparisonPageData {
  comparison?: Comparison;
  list?: Comparison[];
  criteria?: Criteria;
  ranking?: Ranking;
  check?: ConclusionCheck;
  versions?: ComparisonVersionRow[];
  version?: ComparisonVersion;
  types?: ComparisonTypeEntry[];
  lifecycle?: ProjectLifecycle;
  /** What the reader may do to the comparison; everything when left out. */
  rights?: string[];
  /** Whether the reader may create comparisons; true when left out. */
  mayCreate?: boolean;
  /** Whether the project uses Decisions themselves; true when left out. */
  decisionsOn?: boolean;
}

/** Answers every read of the options comparison pages from `data`. */
export function mockComparisonReads(data: ComparisonPageData = {}): void {
  const comparison = data.comparison ?? buildComparison();
  const versions = data.versions ?? [];
  const base = `/api/v1/projects/${PROJECT_ID}/modules/decisions`;
  const own = `${base}/comparisons/${COMPARISON_ID}`;
  spyOn(api, "get").mockImplementation(async (path: string) => {
    const address = path.split("?")[0];
    if (address === own) return comparison;
    if (address === `${own}/criteria`) return data.criteria ?? buildCriteria();
    if (address === `${own}/ranking`) return data.ranking ?? buildRanking();
    if (address === `${own}/conclusion-check`) return data.check ?? buildCheck();
    if (address === `${own}/versions`) return { total_count: versions.length, items: versions };
    if (address.startsWith(`${own}/versions/`)) return data.version ?? buildVersion();
    if (address === `${own}/files`) return [];
    if (address === `${base}/comparisons`) return data.list ?? [comparison];
    if (address === `${base}/comparison-types`) return data.types ?? COMPARISON_TYPES;
    if (address === `${base}/decision-types`) return DECISION_TYPES;
    if (address === `/api/v1/projects/${PROJECT_ID}`) return buildProject({ id: PROJECT_ID, organization_id: "org-1" });
    if (address === `/api/v1/projects/${PROJECT_ID}/lifecycles`) return buildProjectLifecycles([data.lifecycle ?? buildComparisonLifecycle()]);
    if (address === `/api/v1/projects/${PROJECT_ID}/modules/decisions/subcomponents`) {
      return [{ subcomponent_key: "decision", effective_enabled: data.decisionsOn ?? true }];
    }
    if (address.endsWith(`/artefacts/options_comparison/${COMPARISON_ID}/rights`)) return { rights: data.rights ?? ["edit", "approve", "save_template"] };
    if (address.endsWith("/records/options_comparison/columns")) {
      return buildRecordColumns({ label: "Options comparisons", can_copy: data.mayCreate ?? true });
    }
    if (address.endsWith("/link-graph")) return buildGraph([]);
    if (address.endsWith("/end-state")) return buildEndState({ state: comparison.status });
    if (address.endsWith("/approval-advisories")) return [];
    if (address === "/api/v1/orgs/org-1/users") return [];
    throw new Error(`Unmocked GET: ${path}`);
  });
}
