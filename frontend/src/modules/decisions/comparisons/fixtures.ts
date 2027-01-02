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
import { buildGrid, buildRecordColumns } from "../../../testing/recordTablesFixtures";
import { buildEndState, buildProject } from "../../../testing/storybook-helpers";
import { DECISION_TYPES } from "../decisionTypeFixtures";
import { usualSettings } from "./criterionSettings";
import { EMPTY_TEMPLATE } from "./templateText";
import type {
  Cell, ComparisonOption, Evaluator, Evaluators, EvaluatorScoresPage, GridCriterion, Judgement, ModerationCell, ModerationPage, Proposal, ProposalsPage, ScoreGrid,
} from "./partTypes";
import type {
  Comparison, ComparisonSettings, ComparisonTypeEntry, ComparisonVersion, ComparisonVersionRow, ConclusionCheck, Criteria, Criterion, EnforcedGap,
  OrgComparisonSettings, Ranking, SupportingComparison, TypeTemplate, ValueOrigin,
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
    recommendation_reason: null, recommended_options: [], record_codes: [], concluded_at: null, concluded_by_id: null, concluded_by_name: null,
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

/** A value a person entered. */
const ENTERED: ValueOrigin = {
  basis: "entered", is_proposed: false, recorded_by_name: "Alex Morgan", recorded_at: "2027-01-12T09:00:00Z", confirmed_by_name: null,
  confirmed_at: null,
};

/** A value an AI client proposed and nobody has confirmed. */
export const PROPOSED: ValueOrigin = { ...ENTERED, basis: "proposed", is_proposed: true };

export function buildCriterion(overrides: Partial<Criterion> = {}): Criterion {
  return {
    id: "criterion-1", label: "Fit with the need", description: "How completely the option solves the problem.",
    ...usualSettings("scale"), ...ENTERED, weight: "3.000000", share: 75, importance_rank: null, lowest_meaning: "Solves little of it",
    highest_meaning: "Solves all of it", importance_rationale: null, sources: [], hidden_sources: 0, enforced_by_type: null, ...overrides,
  };
}

export function buildCriteria(overrides: Partial<Criteria> = {}): Criteria {
  return {
    row_version: 3, weighting_method: "direct", weight_problem: null, enforced_gaps: [],
    items: [buildCriterion(), buildCriterion({ id: "criterion-2", label: "Total cost", description: null, weight: "1.000000", share: 25 })],
    ...overrides,
  };
}

/** One enforced criterion that is missing and one that is there with another minimum. */
export const ENFORCED_GAPS: EnforcedGap[] = [
  { criterion_id: null, label: "Data location", text: '"Data location" (Pass or Fail, mandatory) is missing.' },
  { criterion_id: "criterion-1", label: "Fit with the need", text: '"Fit with the need" has to be Scale, mandatory, at least 3.' },
];

const NO_GAPS = { missing_criterion_ids: [], failed_criterion_ids: [] };

export function buildRanking(overrides: Partial<Ranking> = {}): Ranking {
  return {
    scores_withheld: false, is_provisional: false, proposed_values: 0, unagreed_cells: 0, rescored_after_opening: false, weight_problem: null,
    unconnected_options: {}, ruled_out_extremes: {}, needs_reassessment: 0, weights_changed_at: null, weights_changed_by_name: null,
    options: [
      { option_id: "option-1", label: "Managed queue", is_recommended: false, state: "ranked", total: "4.7500", rank: 1, ...NO_GAPS },
      { option_id: "option-2", label: "Self-hosted broker", is_recommended: false, state: "ranked", total: "3.5000", rank: 2, ...NO_GAPS },
      {
        option_id: "option-3", label: "Shared database table", is_recommended: false, state: "incomplete", total: null, rank: null,
        missing_criterion_ids: ["criterion-2"], failed_criterion_ids: [],
      },
    ],
    first_ranked: [
      { criterion_id: "criterion-1", share: 75, lower: 16.6667, lower_option_id: "option-2", upper: null, upper_option_id: null, change: -58.3333 },
      { criterion_id: "criterion-2", share: 25, lower: null, lower_option_id: null, upper: 83.3333, upper_option_id: "option-2", change: 58.3333 },
    ],
    recommended: null, ...overrides,
  };
}

export function buildCheck(overrides: Partial<ConclusionCheck> = {}): ConclusionCheck {
  return { row_version: 3, scores_withheld: false, recommended_options: [], reason_required: false, warnings: [], enforced_gaps: [], ...overrides };
}

export function buildVersionRow(overrides: Partial<ComparisonVersionRow> = {}): ComparisonVersionRow {
  return {
    version_number: 1, is_current: true, option_count: 3, recommended_options: [{ id: "option-1", label: "Managed queue" }], record_codes: [],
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
    criteria: buildCriteria(), ranking: buildRanking(), shows_individual: true, evaluators: [], ...overrides,
  };
}

export const TEMPLATE: TypeTemplate = {
  scale_min: 1, scale_max: 5, weighting_method: "direct", scoring_mode: "agreed", spread_threshold: "2",
  criteria: [
    {
      label: "Fit with the need", description: null, ...usualSettings("scale"), weight: "3", importance_rank: null,
      lowest_meaning: "Solves little of it", highest_meaning: "Solves all of it", is_enforced: false, enforced_by_organization: false,
    },
    {
      label: "Meets the security policy", description: null, ...usualSettings("pass_fail"), weight: null, importance_rank: null,
      lowest_meaning: null, highest_meaning: null, is_enforced: false, enforced_by_organization: false,
    },
  ],
};

/** The template with its second criterion enforced. */
export const ENFORCING: TypeTemplate = { ...TEMPLATE, criteria: [TEMPLATE.criteria[0], { ...TEMPLATE.criteria[1], is_enforced: true }] };

/** What a project without a template of its own has in effect while its organisation enforces a criterion. */
export const EMPTY_TEMPLATE_WITH_RULE: TypeTemplate = {
  ...EMPTY_TEMPLATE, criteria: [{ ...TEMPLATE.criteria[1], is_enforced: true, enforced_by_organization: true }],
};

export const COMPARISON_TYPES: ComparisonTypeEntry[] = [
  { id: "ct-1", name: "Solution selection", display_order: 0, is_enabled: true, source: "org", template: TEMPLATE, own_extras: [] },
  { id: "ct-2", name: "Tender evaluation", display_order: 1, is_enabled: true, source: "project_override", template: { ...TEMPLATE, criteria: [] }, own_extras: ["template"] },
  { id: "ct-3", name: "Tool trial", display_order: 2, is_enabled: true, source: "project_local", template: null, own_extras: [] },
];

export function buildSupporting(overrides: Partial<SupportingComparison> = {}): SupportingComparison {
  return {
    id: COMPARISON_ID, project_id: PROJECT_ID, unique_code: "CMP-001", title: "Choose a message broker", status: "concluded",
    recommendation: "Use the **managed queue**.", recommended_options: [{ id: "option-1", label: "Managed queue" }], record_codes: [], ...overrides,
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

// --- the parts --------------------------------------------------------------------------------------------------------

export function buildCell(overrides: Partial<Cell> = {}): Cell {
  return {
    criterion_id: "criterion-1", score: null, result: null, text_value: null, number_value: null, points: null, is_derived: false, rationale: null, needs_reassessment_since: null, is_provisional: false,
    evidence: [], hidden_evidence: 0, ...ENTERED, ...overrides,
  };
}

export function buildOption(overrides: Partial<ComparisonOption> = {}): ComparisonOption {
  return {
    id: "option-1", label: "Managed queue", description: "A queue run by the **provider**.", position: 0, supplier: "Example Cloud",
    external_reference: "Q-1042", url: "https://example.com/queue", is_recommended: false, record: null, record_rating: null, file_count: 0,
    result: { state: "ranked", total: "4.7500", rank: 1, ...NO_GAPS },
    cells: [
      buildCell({ score: "5.000", rationale: "Covers **every** need." }), buildCell({ criterion_id: "criterion-2", score: "4.000" }),
    ],
    ...overrides,
  };
}

/** The options of `buildScores`, with their texts. */
export const OPTIONS: ComparisonOption[] = [
  buildOption(),
  buildOption({
    id: "option-2", label: "Self-hosted broker", position: 1, supplier: null, external_reference: null, url: null, description: null,
    result: { state: "ranked", total: "3.5000", rank: 2, ...NO_GAPS },
    cells: [buildCell({ score: "3.000", ...PROPOSED }), buildCell({ criterion_id: "criterion-2", score: "5.000" })],
  }),
  buildOption({
    id: "option-3", label: "Shared database table", position: 2, supplier: null, external_reference: null, url: null, description: null,
    result: { state: "incomplete", total: null, rank: null, missing_criterion_ids: ["criterion-2"], failed_criterion_ids: [] },
    cells: [buildCell({ score: "2.000", needs_reassessment_since: "2027-01-15T09:00:00Z" })],
  }),
];

/** A criterion as the grid of scores gives it. */
const gridCriterion = (c: Criterion): GridCriterion => ({
  id: c.id, criterion_type: c.criterion_type, is_mandatory: c.is_mandatory, minimum_score: c.minimum_score === null ? null : Number(c.minimum_score),
  is_weighted: c.is_weighted, weight: Number(c.weight), scale_min: c.scale_min, scale_max: c.scale_max, is_in_pairs: c.score_method === "pairwise",
  pass_score: c.pass_score === null ? null : Number(c.pass_score), fail_score: c.fail_score === null ? null : Number(c.fail_score),
  number_scoring: c.number_scoring,
});

export function buildScores(overrides: Partial<ScoreGrid> = {}): ScoreGrid {
  return {
    row_version: 3, scale_min: 1, scale_max: 5, scores_withheld: false, is_provisional: false, proposed_values: 0,
    option_ids: ["option-1", "option-2", "option-3"], option_labels: ["Managed queue", "Self-hosted broker", "Shared database table"],
    recommended_option_ids: [], criteria: [gridCriterion(buildCriterion()), gridCriterion(buildCriteria().items[1])],
    values: [[5, 4], [3, 5], [2, null]], ...overrides,
  };
}

/** One criterion of each type: a Scale with a minimum, a Pass or Fail, a Text and a Number. */
export const EVERY_TYPE: Criteria = buildCriteria({
  items: [
    buildCriterion({ is_mandatory: true, minimum_score: "3.000", share: 100 }),
    buildCriterion({ ...usualSettings("pass_fail"), id: "criterion-pass", label: "Meets the security policy", share: null }),
    buildCriterion({ ...usualSettings("text"), id: "criterion-text", label: "Known limits", share: null }),
    buildCriterion({ ...usualSettings("number"), id: "criterion-number", label: "Price", unit: "EUR per year", share: null }),
  ],
});

/** The scores and options of `EVERY_TYPE`: the second option scores below the minimum. */
export const EVERY_TYPE_SCORES: ScoreGrid = buildScores({
  option_ids: ["option-1", "option-2"], option_labels: ["Managed queue", "Self-hosted broker"], criteria: EVERY_TYPE.items.map(gridCriterion),
  values: [[5, "pass", "given", 12500.5], [2, "pass", null, null]],
});
export const EVERY_TYPE_OPTIONS: ComparisonOption[] = [
  buildOption({
    cells: [
      buildCell({ score: "5.000" }), buildCell({ criterion_id: "criterion-pass", result: "pass" }),
      buildCell({ criterion_id: "criterion-text", text_value: "**256 KB** in one message." }),
      buildCell({ criterion_id: "criterion-number", number_value: "12500.500000" }),
    ],
  }),
  buildOption({
    id: "option-2", label: "Self-hosted broker", position: 1,
    result: { state: "ruled_out", total: null, rank: null, missing_criterion_ids: [], failed_criterion_ids: ["criterion-1"] },
    cells: [buildCell({ score: "2.000" }), buildCell({ criterion_id: "criterion-pass", result: "pass" })],
  }),
];

/** A Scale with its own scale, a Number scored by order and a Pass or Fail; the option that is ruled out has the lowest price. */
export const TWO_SCALES: Criteria = buildCriteria({
  items: [
    buildCriterion({ weight: "1", share: 50, scale_min: 1, scale_max: 10 }),
    buildCriterion({
      ...usualSettings("number"), id: "criterion-number", label: "Price", unit: "EUR", is_weighted: true, weight: "1", share: 50,
      number_scoring: { method: "order", best: "lowest", top: "5", middle: "3", bottom: "1" },
    }),
    buildCriterion({ ...usualSettings("pass_fail"), id: "criterion-pass", label: "Meets the security policy", share: null }),
  ],
});
export const TWO_SCALES_SCORES: ScoreGrid = buildScores({
  criteria: TWO_SCALES.items.map(gridCriterion), values: [[7.75, 200, "pass"], [5.5, 300, "pass"], [10, 100, "fail"]],
});

export function buildEvaluator(overrides: Partial<Evaluator> = {}): Evaluator {
  return {
    id: "evaluator-1", evaluator: ALEX, all_criteria: true, criterion_ids: ["criterion-1", "criterion-2"], is_own: false, submitted_at: null,
    submitted_by_name: null, withdrawn_at: null, withdrawn_reason: null, missing: null, ...overrides,
  };
}

export function buildEvaluators(overrides: Partial<Evaluators> = {}): Evaluators {
  return {
    row_version: 3, scoring_stage: "scoring", opened_at: null, opened_by_name: null, opened_reason: null, rescored_after_opening: false,
    may_moderate: true, may_edit: true,
    items: [
      buildEvaluator({ is_own: true, missing: { "criterion-2": 1 } }),
      buildEvaluator({ id: "evaluator-2", evaluator: PLATFORM, all_criteria: false, criterion_ids: ["criterion-1"], submitted_at: "2027-01-14T09:00:00Z" }),
    ],
    ...overrides,
  };
}

/** The reader's own scores as an evaluator. */
export function buildOwnScores(overrides: Partial<EvaluatorScoresPage> = {}): EvaluatorScoresPage {
  return {
    row_version: 3, evaluator_id: "evaluator-1", is_editable: true, total_count: 3,
    items: OPTIONS.map(({ id, label, cells }) => ({
      option_id: id, label,
      cells: ["criterion-1", "criterion-2"].map((criterion) => ({ ...(cells.find((c) => c.criterion_id === criterion) ?? buildCell({ criterion_id: criterion })), ...ENTERED })),
    })),
    ...overrides,
  };
}

export function buildModerationCell(overrides: Partial<ModerationCell> = {}): ModerationCell {
  const value = { result: null, text_value: null, number_value: null, is_counted: true, is_proposed: false, is_submitted: true, evidence: [], hidden_evidence: 0 };
  return {
    option_id: "option-1", option_label: "Managed queue", criterion_id: "criterion-1", criterion_label: "Fit with the need", criterion_type: "scale",
    scale_min: 1, scale_max: 5, unit: null, lowest: "2.000", highest: "5.000", mean: "3.500", spread: "3.000", unanimous_result: null, unanimous_number: null, is_marked: true, is_agreed: false, needs_agreement: true, agreed_score: null,
    agreed_result: null, agreed_text: null, agreed_number: null, agreed_rationale: null, proposed_score: null, proposed_result: null, proposed_text: null, proposed_number: null, proposed_rationale: null,
    values: [
      { ...value, evaluator_id: "evaluator-1", score: "5.000", rationale: "Covers every need." },
      { ...value, evaluator_id: "evaluator-2", score: "2.000", rationale: "Ordering is **not** kept." },
    ],
    ...overrides,
  };
}

export function buildModeration(overrides: Partial<ModerationPage> = {}): ModerationPage {
  const items = [
    buildModerationCell(),
    buildModerationCell({ criterion_id: "criterion-2", criterion_label: "Total cost", lowest: "4.000", highest: "4.000", mean: "4.000", spread: "0.000", is_marked: false }),
  ];
  return {
    row_version: 3, scoring_stage: "moderation", shows_individual: true, spread_threshold: "2", cell_count: 2, unagreed_cells: 2, marked_cells: 1,
    total_count: items.length, items, ...overrides,
  };
}

export function buildProposal(overrides: Partial<Proposal> = {}): Proposal {
  return {
    id: "proposal-1", kind: "score", criterion_label: "Fit with the need", criterion_type: "scale", is_mandatory: false, minimum_score: null, unit: null, number_scoring: null,
    text_value: null, number_value: null, option_label: "Self-hosted broker", score: "3.000",
    result: null, weight: null, importance_rank: null, preferred_label: null, other_label: null, strength: null, rationale: "Needs an operator.",
    ...PROPOSED, ...overrides,
  };
}

export function buildProposals(overrides: Partial<ProposalsPage> = {}): ProposalsPage {
  const items = [
    buildProposal(),
    buildProposal({
      id: "proposal-2", kind: "weight_judgement", option_label: null, score: null, criterion_label: null, preferred_label: "Fit with the need",
      other_label: "Total cost", strength: 3, rationale: null,
    }),
  ];
  return { row_version: 3, total_count: items.length, recorded_until: "2027-01-12T09:00:00Z", items, ...overrides };
}

export function buildJudgement(overrides: Partial<Judgement> = {}): Judgement {
  return {
    id: "judgement-1", preferred_id: "criterion-1", other_id: "criterion-2", strength: 3, rationale: "Fit decides.", needs_reassessment_since: null,
    ...ENTERED, ...overrides,
  };
}

/** The record types a comparison can name, as the links options answer them. */
const LINK_OPTIONS = [{
  link_type_id: "lt-1", other_types: [{ type: "pain_point", label: "Pain Points" }, { type: "requirement", label: "Requirements" }],
}];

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
  scores?: ScoreGrid;
  options?: ComparisonOption[];
  evaluators?: Evaluators;
  ownScores?: EvaluatorScoresPage;
  moderation?: ModerationPage;
  proposals?: ProposalsPage;
  judgements?: Judgement[];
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
  const options = data.options ?? OPTIONS;
  const base = `/api/v1/projects/${PROJECT_ID}/modules/decisions`;
  const own = `${base}/comparisons/${COMPARISON_ID}`;
  spyOn(api, "get").mockImplementation(async (path: string) => {
    const address = path.split("?")[0];
    if (address === own) return comparison;
    if (address === `${own}/criteria`) return data.criteria ?? buildCriteria();
    if (address === `${own}/ranking`) return data.ranking ?? buildRanking();
    if (address === `${own}/scores`) return data.scores ?? buildScores();
    if (address === `${own}/options`) return { row_version: 3, total_count: options.length, scores_withheld: false, items: options };
    if (address.startsWith(`${own}/options/`)) return [];
    if (address === `${own}/evaluators`) return data.evaluators ?? buildEvaluators();
    if (/\/evaluators\/[^/]+\/scores$/.test(address)) return data.ownScores ?? buildOwnScores();
    if (address === `${own}/moderation`) return data.moderation ?? buildModeration();
    if (address.endsWith("/proposals")) return data.proposals ?? buildProposals();
    if (address.endsWith("judgements")) {
      return { row_version: 3, scores_withheld: false, items: [], judgements: data.judgements ?? [buildJudgement()], proposed_pairs: 0 };
    }
    if (/\/versions\/\d+\/options$/.test(address)) {
      return { total_count: options.length, shows_individual: true, items: options.map((option) => ({ ...option, moderation: [] })) };
    }
    if (address.endsWith("/link-types")) return LINK_OPTIONS;
    if (address.endsWith("/grid")) return buildGrid();
    if (address.endsWith("/scope-options")) return [];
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
    if (/\/records\/[^/]+\/columns$/.test(address)) return buildRecordColumns();
    if (address.endsWith("/link-graph")) return buildGraph([]);
    if (address.endsWith("/end-state")) return buildEndState({ state: comparison.status });
    if (address.endsWith("/approval-advisories")) return [];
    if (address === "/api/v1/orgs/org-1/users") return [];
    throw new Error(`Unmocked GET: ${path}`);
  });
}
