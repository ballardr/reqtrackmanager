/**
 * Module: modules/decisions/comparisons/types
 *
 * The TypeScript shapes of options comparisons and their label, description and tone maps, mirroring
 * `backend/app/modules/decisions/comparisons/` (`schemas.py`, `part_schemas.py`, `version_schemas.py`, `type_templates.py`).
 *
 * Design decisions:
 * - A decimal arrives as a string, as the server sends it, so no score is changed by a conversion; `amount` shows one.
 * - Only the fields a screen reads are declared for the parts of a comparison. Options, scores, pairwise answers, proposals and
 *   evaluators are in `partTypes`.
 */
import type { ProjectScopedRow } from "../../../api/projectScope";
import type { BadgeTone, Principal, PrincipalRef } from "../../../api/types";
import type { EffectiveTypeRow, OrgTypeRow } from "../../../components/TypeVocabularyPanels";
import type { AssessmentCriterionType, NumberScoringMethod } from "../../../utils/assessment";
import type { CriterionSettings } from "./criterionSettings";
import type { Evaluator } from "./partTypes";

// --- the record -------------------------------------------------------------------------------------------------------

export type ComparisonStatus = "draft" | "in_progress" | "concluded" | "approved" | "withdrawn" | "abandoned";

export const COMPARISON_STATUS_LABEL: Record<ComparisonStatus, string> = {
  draft: "Draft",
  in_progress: "In progress",
  concluded: "Concluded",
  approved: "Approved",
  withdrawn: "Withdrawn",
  abandoned: "Abandoned",
};

/** What each status means, the tooltip of its step in the lifecycle track. */
export const COMPARISON_STATUS_DESCRIPTION: Record<ComparisonStatus, string> = {
  draft: "Being prepared; the question, options and criteria can be edited.",
  in_progress: "The options are being scored against the criteria.",
  concluded: "The result and the recommendation are recorded as a version. The content is locked.",
  approved: "Formally approved with everything in it. The content is locked.",
  withdrawn: "Taken out of force, with a reason. The content is locked. It can be reinstated.",
  abandoned: "Dropped before it was concluded, with a reason. It can be restarted.",
};

/** As `DECISION_STATUS_TONE`: muted = not yet actionable or ended, info = being worked on, accent = a result. */
export const COMPARISON_STATUS_TONE: Record<ComparisonStatus, BadgeTone> = {
  draft: "muted",
  in_progress: "info",
  concluded: "accent",
  approved: "accent",
  withdrawn: "muted",
  abandoned: "muted",
};

/** Comparisons still being worked on; the list opens on these. */
export const COMPARISON_OPEN_STATUSES: readonly ComparisonStatus[] = ["draft", "in_progress"];

export type WeightingMethod = "direct" | "ranked" | "pairwise";
export type ScoringMode = "agreed" | "independent";
export type CriterionType = AssessmentCriterionType;
export type ScoreMethod = "scale" | "pairwise";

export const WEIGHTING_METHOD_LABEL: Record<WeightingMethod, string> = {
  direct: "Entered weights",
  ranked: "Order of importance",
  pairwise: "Pairwise comparison",
};

export const SCORING_MODE_LABEL: Record<ScoringMode, string> = {
  agreed: "Agreed scores",
  independent: "Independent evaluators",
};

export const CRITERION_TYPE_LABEL: Record<CriterionType, string> = { scale: "Scale", pass_fail: "Pass or Fail", text: "Text", number: "Number" };

/** What a value under each type is called. */
export const VALUE_NAME: Record<CriterionType, string> = { scale: "Score", pass_fail: "Result", text: "Text", number: "Number" };

export const NUMBER_SCORING_LABEL: Record<NumberScoringMethod, string> = {
  ranges: "By ranges", proportion: "In proportion between two numbers", order: "By order among the options",
};

export const SCORE_METHOD_LABEL: Record<ScoreMethod, string> = { scale: "Score on the scale", pairwise: "Pairwise comparison" };

/** An option a comparison recommends. */
export interface RecommendedOption {
  id: string;
  label: string;
}

export interface Comparison extends ProjectScopedRow {
  id: string;
  project_id: string;
  unique_code: string;
  title: string;
  question: string | null;
  comparison_type_id: string;
  /** The type's name in this project, also when the project hides or disables the type. */
  comparison_type_name: string | null;
  status: ComparisonStatus;
  allowed_next_statuses: ComparisonStatus[];
  owner: Principal;
  moderator: Principal | null;
  due_date: string | null;
  is_overdue: boolean;
  scale_min: number;
  scale_max: number;
  weighting_method: WeightingMethod;
  scoring_mode: ScoringMode;
  spread_threshold: string;
  scoring_opened_at: string | null;
  scoring_opened_reason: string | null;
  rescored_after_opening: boolean;
  summary: string | null;
  recommendation: string | null;
  recommendation_reason: string | null;
  recommended_options: RecommendedOption[];
  /** Codes of the project's own records that names here may start with; `useShownNames` shows such a name. */
  record_codes: string[];
  concluded_at: string | null;
  concluded_by_id: string | null;
  concluded_by_name: string | null;
  approved_at: string | null;
  approved_by_id: string | null;
  approved_by_name: string | null;
  approval_comment: string | null;
  /** Why the comparison was returned to work or reopened; null once it is concluded again. */
  status_reason: string | null;
  creator_id: string;
  is_locked: boolean;
  row_version: number;
  created_at: string;
  updated_at: string;
}

/** What the create form sends. */
export interface ComparisonCreateValues {
  title: string;
  comparison_type_id: string;
  question: string | null;
  owner: PrincipalRef | null;
  moderator: PrincipalRef | null;
  due_date: string | null;
  /** Whether the comparison starts with the criteria and settings of its type's template. */
  apply_template: boolean;
}

/** What the edit form sends; the page adds the version it was based on. */
export interface ComparisonUpdateValues extends Omit<ComparisonCreateValues, "apply_template"> {
  summary: string | null;
  recommendation: string | null;
}

/** A comparison linked to a Decision, with what it recommends. */
export interface SupportingComparison extends ProjectScopedRow {
  id: string;
  project_id: string;
  unique_code: string;
  title: string;
  status: ComparisonStatus;
  recommendation: string | null;
  recommended_options: RecommendedOption[];
  /** Codes of the project's own records that names here may start with; `useShownNames` shows such a name. */
  record_codes: string[];
}

// --- the parts a screen reads -----------------------------------------------------------------------------------------

/** A record a part names. With `is_readable` false the reader is told only that there is one. */
export interface PartReference {
  is_readable: boolean;
  is_deleted: boolean;
  record_type: string | null;
  record_type_label: string | null;
  record_id: string | null;
  unique_code: string | null;
  title: string | null;
  status: string | null;
  is_ended: boolean;
  project_id: string | null;
  project_code: string | null;
  organization_id: string | null;
  organization_code: string | null;
}

/** Whose judgement a value is: entered by a person, a person's answer recorded by an AI client, or the client's own view. */
export type ValueBasis = "entered" | "answered" | "proposed";

/** Who recorded a value and who confirmed it. */
export interface ValueOrigin {
  basis: ValueBasis | null;
  /** Proposed by an AI client and not confirmed by a person. */
  is_proposed: boolean;
  recorded_by_name: string | null;
  recorded_at: string | null;
  confirmed_by_name: string | null;
  confirmed_at: string | null;
}

/** One criterion of a comparison or a version. */
export interface Criterion extends ValueOrigin, CriterionSettings {
  id: string;
  label: string;
  description: string | null;
  weight: string;
  /** Percentage of the total weight; null for a criterion without a weight and while the weights give no result. */
  share: number | null;
  importance_rank: number | null;
  lowest_meaning: string | null;
  highest_meaning: string | null;
  importance_rationale: string | null;
  sources: PartReference[];
  hidden_sources: number;
  /** The name of the comparison type that enforces the criterion; null for an ordinary one. */
  enforced_by_type: string | null;
}

/** An enforced criterion that is missing, or is there with other settings. It stops a conclusion. */
export interface EnforcedGap {
  /** The criterion that differs; null for one that is missing. */
  criterion_id: string | null;
  label: string;
  text: string;
}

export interface Criteria {
  row_version: number;
  weighting_method: WeightingMethod;
  /** Why the weights give no result yet; null when they do. */
  weight_problem: string | null;
  enforced_gaps: EnforcedGap[];
  items: Criterion[];
}

export type OptionState = "ranked" | "incomplete" | "ruled_out" | "passed";

export const OPTION_STATE_LABEL: Record<OptionState, string> = {
  ranked: "Ranked",
  incomplete: "Incomplete",
  ruled_out: "Ruled out",
  passed: "Meets every mandatory criterion",
};

/** What the scores say about one option. */
export interface OptionResult {
  state: OptionState;
  total: string | null;
  rank: number | null;
  missing_criterion_ids: string[];
  failed_criterion_ids: string[];
}

/** One option's place in the result. */
export interface RankedOption extends OptionResult {
  option_id: string;
  label: string;
  is_recommended: boolean;
}

/** How far one criterion's share of the weight can move before the result changes. */
export interface CriterionSensitivity {
  criterion_id: string;
  share: number;
  lower: number | null;
  lower_option_id: string | null;
  upper: number | null;
  upper_option_id: string | null;
  change: number | null;
}

/** A comparison's result, or a version's. */
export interface Ranking {
  scores_withheld: boolean;
  is_provisional: boolean;
  /** Values of the result that an AI client proposed and nobody has confirmed. */
  proposed_values: number;
  unagreed_cells: number;
  rescored_after_opening: boolean;
  weight_problem: string | null;
  /** By criterion scored in pairs: the options its answers do not reach. */
  unconnected_options: Record<string, string[]>;
  /** By Number criterion scored by order: the ruled-out options that alone hold the best or worst number. */
  ruled_out_extremes: Record<string, string[]>;
  options: RankedOption[];
  /** Null where there is no lead to examine. */
  first_ranked: CriterionSensitivity[] | null;
  recommended: CriterionSensitivity[] | null;
  /** Values given before a record they rest on changed. */
  needs_reassessment: number;
  weights_changed_at: string | null;
  weights_changed_by_name: string | null;
}

// --- concluding -------------------------------------------------------------------------------------------------------

/** Something the person who concludes should know. It never stops them. */
export interface ConclusionWarning {
  kind: string;
  count: number;
  text: string;
}

export interface ConclusionCheck {
  row_version: number;
  scores_withheld: boolean;
  recommended_options: RecommendedOption[];
  reason_required: boolean | null;
  warnings: ConclusionWarning[];
  enforced_gaps: EnforcedGap[];
}

export interface ConcludeValues {
  recommended_option_ids: string[];
  recommendation_reason: string | null;
  summary: string | null;
  recommendation: string | null;
}

/** The draft Decision made from a comparison. */
export interface DecisionCreated {
  decision_id: string;
  unique_code: string;
  is_linked: boolean;
  notices: string[];
}

// --- versions ---------------------------------------------------------------------------------------------------------

export type VersionEnd = "returned" | "reopened";

/** One conclusion of a comparison, without its content. */
export interface ComparisonVersionRow {
  version_number: number;
  is_current: boolean;
  option_count: number;
  recommended_options: RecommendedOption[];
  /** Codes of the project's own records that names here may start with; `useShownNames` shows such a name. */
  record_codes: string[];
  concluded_at: string;
  concluded_by_id: string | null;
  concluded_by_name: string | null;
  approved_at: string | null;
  approved_by_id: string | null;
  approved_by_name: string | null;
  approval_comment: string | null;
  is_self_approved: boolean;
  ended_as: VersionEnd | null;
  ended_at: string | null;
  ended_by_id: string | null;
  ended_by_name: string | null;
  ended_reason: string | null;
}

export interface ComparisonVersionsPage {
  total_count: number;
  items: ComparisonVersionRow[];
}

/** What one conclusion said. */
export interface ComparisonVersion extends ComparisonVersionRow {
  title: string;
  question: string | null;
  comparison_type_name: string | null;
  owner: Principal | null;
  moderator: Principal | null;
  scale_min: number;
  scale_max: number;
  weighting_method: WeightingMethod;
  scoring_mode: ScoringMode;
  summary: string | null;
  recommendation: string | null;
  recommendation_reason: string | null;
  warnings: ConclusionWarning[];
  /** `file_id` is null for a file that is no longer attached. */
  files: { file_id: string | null; filename: string; option_id: string | null }[];
  criteria: Criteria;
  ranking: Ranking;
  /** Whether the reader is shown each evaluator's scores and reasons. */
  shows_individual: boolean;
  evaluators: Evaluator[];
}

// --- types and their templates ----------------------------------------------------------------------------------------

export interface TemplateCriterion extends CriterionSettings {
  label: string;
  description: string | null;
  /** Only with entered weights; null starts with an equal weight. */
  weight: string | null;
  /** Only with an order of importance, 1 first. */
  importance_rank: number | null;
  lowest_meaning: string | null;
  highest_meaning: string | null;
  /** Whether every comparison of the type has the criterion, with its type, mandatory setting and minimum fixed. */
  is_enforced: boolean;
  /** Whether the rule is the organisation's, which a project's template cannot change. Decided by the server. */
  enforced_by_organization: boolean;
}

/** What a new comparison of a type starts with. */
export interface TypeTemplate {
  scale_min: number;
  scale_max: number;
  weighting_method: WeightingMethod;
  scoring_mode: ScoringMode;
  spread_threshold: string;
  criteria: TemplateCriterion[];
}

/** One comparison type of a project's list; `template` is the one in effect there. */
export interface ComparisonTypeEntry extends EffectiveTypeRow {
  template: TypeTemplate | null;
  /** Holds `template` when the template is the project's own. */
  own_extras: string[];
}

export interface OrgComparisonType extends OrgTypeRow {
  template: TypeTemplate | null;
}

// --- settings ---------------------------------------------------------------------------------------------------------

export type ModerationBy = "editors" | "moderator";
export type SettingSource = "project" | "parent_project" | "organization" | "default";

export const MODERATION_BY_LABEL: Record<ModerationBy, string> = {
  editors: "Moderator, owner and Comparison Leads",
  moderator: "Moderator only",
};

export const SETTING_SOURCE_LABEL: Record<SettingSource, string> = {
  project: "Set on this project",
  parent_project: "Inherited from parent project",
  organization: "Inherited from organisation",
  default: "Module default",
};

/** The project's comparison settings in effect and its own choices (null follows the next level). */
export interface ComparisonSettings {
  concluded_counts_as_approved: boolean;
  concluded_counts_as_approved_source: SettingSource;
  own_concluded_counts_as_approved: boolean | null;
  /** What applies without the project's own choice. */
  inherited_concluded_counts_as_approved: boolean;
  inherited_concluded_counts_as_approved_source: SettingSource;
  moderation_by: ModerationBy;
  moderation_by_source: SettingSource;
  own_moderation_by: ModerationBy | null;
  inherited_moderation_by: ModerationBy;
  inherited_moderation_by_source: SettingSource;
}

export interface OrgComparisonSettings {
  concluded_counts_as_approved: boolean;
  own_concluded_counts_as_approved: boolean | null;
  moderation_by: ModerationBy;
  own_moderation_by: ModerationBy | null;
}

/** Choices to store; a field left out is kept and null removes the choice. */
export interface ComparisonSettingsChoices {
  concluded_counts_as_approved?: boolean | null;
  moderation_by?: ModerationBy | null;
}

// --- showing values ---------------------------------------------------------------------------------------------------

/**
 * A stored decimal as it is shown.
 *
 * @param value The server's decimal (or a number), or null.
 * @param digits The most decimal places.
 * @returns The number without trailing zeros, or an em dash for none.
 */
export function amount(value: string | number | null, digits = 2): string {
  return value === null ? "—" : String(Number(Number(value).toFixed(digits)));
}
