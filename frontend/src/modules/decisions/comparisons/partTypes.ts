/**
 * Module: modules/decisions/comparisons/partTypes
 *
 * The TypeScript shapes of the parts of an options comparison that are edited on its page: options and their cells, scores,
 * pairwise answers, values an AI client proposed, evaluators and moderation. Mirrors
 * `backend/app/modules/decisions/comparisons/part_schemas.py`.
 *
 * Design decisions: as `types`, a decimal stays the server's string; only the compact score grid, which the browser calculates
 * with, holds numbers.
 */
import type { Principal, PrincipalRef } from "../../../api/types";
import type { NumberScoring } from "../../../utils/assessment";
import type { CriterionSettings } from "./criterionSettings";
import type {
  CriterionType, OptionResult, PartReference, ScoringMode, ValueOrigin, WeightingMethod,
} from "./types";

export type AssessmentResult = "pass" | "fail" | "not_assessed";

export const ASSESSMENT_RESULT_LABEL: Record<AssessmentResult, string> = { pass: "Pass", fail: "Fail", not_assessed: "Not assessed" };

/** A record as a request names it. */
export interface RecordRefIn {
  type: string;
  id: string;
}

/** What every write answers: the comparison's new version and what the person should know. */
export interface PartsChanged {
  row_version: number;
  notices: string[];
}

/** What applying the enforced criteria did. */
export interface EnforcedApplied extends PartsChanged {
  criteria_added: number;
  criteria_changed: number;
}

// --- settings and criteria --------------------------------------------------------------------------------------------

/** What happens to the scores already given when their scale changes: they stay as they are, or keep their place on the scale. */
export type ExistingScores = "keep" | "convert";

/** What a request adds once the person answered the server's question about the values already given. */
export interface ExistingAnswers {
  discard_scores?: boolean;
  existing_scores?: ExistingScores;
}

export interface ScoringValues {
  scale_min: number;
  scale_max: number;
  weighting_method: WeightingMethod;
  scoring_mode: ScoringMode;
  spread_threshold: string;
  confirm_mode_change?: boolean;
  existing_scores?: ExistingScores;
}

/** What the criterion form sends. Without settings the server chooses them from the source records of a new criterion. */
export interface CriterionValues extends Partial<CriterionSettings>, ExistingAnswers {
  /** Null takes the code and title of the first source; only for a new criterion. */
  label: string | null;
  description: string | null;
  lowest_meaning: string | null;
  highest_meaning: string | null;
  importance_rationale: string | null;
  sources: RecordRefIn[];
}

/** One criterion's weight (entered weights) or place in the order (order of importance). */
export interface WeightEntry {
  criterion_id: string;
  weight?: string;
  importance_rank?: number;
}

// --- options and cells ------------------------------------------------------------------------------------------------

export interface OptionValues {
  /** Null takes the code and title of the record; only for a new option. */
  label: string | null;
  description: string | null;
  supplier: string | null;
  external_reference: string | null;
  url: string | null;
  record: RecordRefIn | null;
}

/** One option under one criterion. */
export interface Cell extends ValueOrigin {
  criterion_id: string;
  score: string | null;
  result: AssessmentResult | null;
  /** Markdown. */
  text_value: string | null;
  number_value: string | null;
  /** What a number scores on the criterion's scale, where it adds to the total. */
  points: string | null;
  /** Calculated from pairwise answers. */
  is_derived: boolean;
  rationale: string | null;
  needs_reassessment_since: string | null;
  /** No score is agreed: the value is the mean, or the common result or number, of the evaluators'. */
  is_provisional: boolean;
  evidence: PartReference[];
  hidden_evidence: number;
}

export interface ComparisonOption {
  id: string;
  label: string;
  description: string | null;
  position: number;
  supplier: string | null;
  external_reference: string | null;
  url: string | null;
  is_recommended: boolean;
  record: PartReference | null;
  /** The named record's own rating. It never enters the total. */
  record_rating: string | null;
  file_count: number;
  result: OptionResult | null;
  cells: Cell[];
}

export interface OptionsPage {
  row_version: number;
  total_count: number;
  scores_withheld: boolean;
  items: ComparisonOption[];
}

export interface OptionsAdded extends PartsChanged {
  option_ids: string[];
  already_present: number;
}

/** What is stored for one cell; a field left out is kept. */
export interface ScoreEntry {
  option_id: string;
  criterion_id: string;
  score?: string | null;
  result?: AssessmentResult | null;
  text_value?: string | null;
  number_value?: string | null;
  rationale?: string | null;
  evidence?: RecordRefIn[];
}

/** A criterion as the result is calculated from it; `weight` counts only where `is_weighted`. */
export interface GridCriterion {
  id: string;
  criterion_type: CriterionType;
  is_mandatory: boolean;
  minimum_score: number | null;
  is_weighted: boolean;
  weight: number;
  /** Its own scale; both null for the comparison's. */
  scale_min: number | null;
  scale_max: number | null;
  is_in_pairs: boolean;
  pass_score: number | null;
  fail_score: number | null;
  number_scoring: NumberScoring | null;
}

/** Every score without its text: one row per option and one column per criterion. A text is only said to be given. */
export interface ScoreGrid {
  row_version: number;
  scale_min: number;
  scale_max: number;
  scores_withheld: boolean;
  is_provisional: boolean;
  proposed_values: number;
  option_ids: string[];
  option_labels: string[];
  recommended_option_ids: string[];
  criteria: GridCriterion[];
  values: (number | string | null)[][];
}

// --- pairwise answers -------------------------------------------------------------------------------------------------

export interface JudgementValue {
  preferred_id: string;
  other_id: string;
  strength: number;
  rationale?: string | null;
}

export interface Judgement extends JudgementValue, ValueOrigin {
  id: string;
  needs_reassessment_since: string | null;
}

export interface Judgements {
  row_version: number;
  scores_withheld: boolean;
  items: string[];
  judgements: Judgement[];
  proposed_pairs: number;
}

export interface JudgementsChange {
  judgements: JudgementValue[];
  remove: { first_id: string; second_id: string }[];
}

// --- proposals --------------------------------------------------------------------------------------------------------

export type ProposalKind = "importance" | "weight_judgement" | "score" | "option_judgement";

/** A value an AI client proposed and nobody has confirmed. */
export interface Proposal extends ValueOrigin {
  id: string;
  kind: ProposalKind;
  criterion_label: string | null;
  criterion_type: CriterionType | null;
  is_mandatory: boolean | null;
  minimum_score: string | null;
  unit: string | null;
  number_scoring: NumberScoring | null;
  option_label: string | null;
  score: string | null;
  result: AssessmentResult | null;
  text_value: string | null;
  number_value: string | null;
  weight: string | null;
  importance_rank: number | null;
  preferred_label: string | null;
  other_label: string | null;
  strength: number | null;
  rationale: string | null;
}

export interface ProposalsPage {
  row_version: number;
  total_count: number;
  recorded_until: string | null;
  items: Proposal[];
}

export interface ProposalsResolved extends PartsChanged {
  resolved: number;
  remaining: number;
}

// --- evaluators and moderation ----------------------------------------------------------------------------------------

export type ScoringStage = "scoring" | "moderation" | "agreed";

export const SCORING_STAGE_LABEL: Record<ScoringStage, string> = {
  scoring: "Evaluators are scoring; their scores are sealed",
  moderation: "The scores are open for moderation",
  agreed: "Every score is agreed",
};

export interface Evaluator {
  id: string;
  evaluator: Principal;
  all_criteria: boolean;
  /** The criteria scored, in order. */
  criterion_ids: string[];
  /** The reader is this evaluator, or a member of the group that is. */
  is_own: boolean;
  submitted_at: string | null;
  submitted_by_name: string | null;
  withdrawn_at: string | null;
  withdrawn_reason: string | null;
  /** The reader's own evaluator only: options still to score, by criterion. */
  missing: Record<string, number> | null;
}

export interface Evaluators {
  row_version: number;
  scoring_stage: ScoringStage | null;
  opened_at: string | null;
  opened_by_name: string | null;
  opened_reason: string | null;
  rescored_after_opening: boolean;
  may_moderate: boolean;
  may_edit: boolean;
  items: Evaluator[];
}

export interface EvaluatorAddValues {
  evaluator: PrincipalRef;
  each_member: boolean;
  /** Empty for every criterion. */
  criterion_ids: string[];
}

/** A page of one evaluator's own scores. */
export interface EvaluatorScoresPage {
  row_version: number;
  evaluator_id: string;
  is_editable: boolean;
  total_count: number;
  items: { option_id: string; label: string; cells: Cell[] }[];
}

/** What one evaluator gave a cell. */
export interface EvaluatorValue {
  evaluator_id: string;
  score: string | null;
  result: AssessmentResult | null;
  text_value: string | null;
  number_value: string | null;
  rationale: string | null;
  /** False for a withdrawn evaluator and for a proposal the evaluator did not confirm. */
  is_counted: boolean;
  is_proposed: boolean;
  is_submitted: boolean;
  evidence: PartReference[];
  hidden_evidence: number;
}

/** One option under one criterion: the evaluators' values and the agreed one. */
export interface ModerationCell {
  option_id: string;
  option_label: string;
  criterion_id: string;
  criterion_label: string;
  criterion_type: CriterionType;
  /** The scale its scores are given on. */
  scale_min: number;
  scale_max: number;
  unit: string | null;
  lowest: string | null;
  highest: string | null;
  mean: string | null;
  spread: string | null;
  unanimous_result: AssessmentResult | null;
  unanimous_number: string | null;
  /** The scores differ by the threshold or more, or the results or numbers are not the same. */
  is_marked: boolean;
  is_agreed: boolean;
  /** No value is agreed and the result waits for one. */
  needs_agreement: boolean;
  agreed_score: string | null;
  agreed_result: AssessmentResult | null;
  agreed_text: string | null;
  agreed_number: string | null;
  agreed_rationale: string | null;
  proposed_score: string | null;
  proposed_result: AssessmentResult | null;
  proposed_text: string | null;
  proposed_number: string | null;
  proposed_rationale: string | null;
  values: EvaluatorValue[];
}

export type ModerationShow = "all" | "unagreed" | "marked";

export const MODERATION_SHOW_LABEL: Record<ModerationShow, string> = {
  all: "All scores",
  unagreed: "Not agreed",
  marked: "To discuss",
};

export interface ModerationPage {
  row_version: number;
  scoring_stage: ScoringStage;
  shows_individual: boolean;
  spread_threshold: string;
  cell_count: number;
  unagreed_cells: number;
  marked_cells: number;
  total_count: number;
  items: ModerationCell[];
}

/** An option as a version holds it, with what was moderated. */
export interface VersionOption extends ComparisonOption {
  moderation: ModerationCell[];
}

export interface VersionOptionsPage {
  total_count: number;
  shows_individual: boolean;
  items: VersionOption[];
}
