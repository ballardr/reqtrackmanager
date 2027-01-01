/**
 * Module: modules/decisions/comparisons/types
 *
 * The TypeScript shapes of options comparisons and their label, description and tone maps, mirroring
 * `backend/app/modules/decisions/comparisons/` (`schemas.py`, `part_schemas.py`, `version_schemas.py`, `type_templates.py`).
 *
 * Design decisions:
 * - A decimal arrives as a string, as the server sends it, so no score is changed by a conversion; `amount` shows one.
 * - Only the fields a screen reads are declared for the parts of a comparison.
 */
import type { ProjectScopedRow } from "../../../api/projectScope";
import type { BadgeTone, Principal, PrincipalRef } from "../../../api/types";
import type { EffectiveTypeRow, OrgTypeRow } from "../../../components/TypeVocabularyPanels";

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
export type CriterionKind = "mandatory" | "weighted";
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

export const CRITERION_KIND_LABEL: Record<CriterionKind, string> = { mandatory: "Mandatory", weighted: "Weighted" };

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
}

// --- the parts a screen reads -----------------------------------------------------------------------------------------

/** One criterion of a comparison or a version. */
export interface Criterion {
  id: string;
  label: string;
  description: string | null;
  kind: CriterionKind;
  score_method: ScoreMethod;
  /** How the weight was given; null while nobody has given one. */
  basis: string | null;
  weight: string;
  /** Percentage of the total weight; null for a mandatory criterion and while the weights give no result. */
  share: number | null;
  importance_rank: number | null;
  lowest_meaning: string | null;
  highest_meaning: string | null;
}

export interface Criteria {
  row_version: number;
  weighting_method: WeightingMethod;
  /** Why the weights give no result yet; null when they do. */
  weight_problem: string | null;
  items: Criterion[];
}

export type OptionState = "ranked" | "incomplete" | "ruled_out" | "passed";

export const OPTION_STATE_LABEL: Record<OptionState, string> = {
  ranked: "Ranked",
  incomplete: "Incomplete",
  ruled_out: "Ruled out",
  passed: "Meets every mandatory criterion",
};

/** One option's place in the result. */
export interface RankedOption {
  option_id: string;
  label: string;
  is_recommended: boolean;
  state: OptionState;
  total: string | null;
  rank: number | null;
}

/** A comparison's result, or a version's. */
export interface Ranking {
  scores_withheld: boolean;
  is_provisional: boolean;
  weight_problem: string | null;
  options: RankedOption[];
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
}

// --- types and their templates ----------------------------------------------------------------------------------------

export interface TemplateCriterion {
  label: string;
  description: string | null;
  kind: CriterionKind;
  score_method: ScoreMethod;
  /** Only with entered weights; null starts with an equal weight. */
  weight: string | null;
  /** Only with an order of importance, 1 first. */
  importance_rank: number | null;
  lowest_meaning: string | null;
  highest_meaning: string | null;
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
