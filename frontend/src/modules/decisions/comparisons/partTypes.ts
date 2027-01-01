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
import type {
  CriterionKind, OptionResult, PartReference, ScoreMethod, ScoringMode, ValueOrigin, WeightingMethod,
} from "./types";

export type MandatoryResult = "pass" | "fail" | "not_assessed";

export const MANDATORY_RESULT_LABEL: Record<MandatoryResult, string> = { pass: "Pass", fail: "Fail", not_assessed: "Not assessed" };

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

// --- settings and criteria --------------------------------------------------------------------------------------------

export interface ScoringValues {
  scale_min: number;
  scale_max: number;
  weighting_method: WeightingMethod;
  scoring_mode: ScoringMode;
  spread_threshold: string;
  confirm_mode_change?: boolean;
}

export interface CriterionValues {
  /** Null takes the code and title of the first source; only for a new criterion. */
  label: string | null;
  kind: CriterionKind;
  description: string | null;
  score_method: ScoreMethod;
  lowest_meaning: string | null;
  highest_meaning: string | null;
  importance_rationale: string | null;
  sources: RecordRefIn[];
  discard_scores?: boolean;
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
  result: MandatoryResult | null;
  /** Calculated from pairwise answers. */
  is_derived: boolean;
  rationale: string | null;
  needs_reassessment_since: string | null;
  /** No score is agreed: the value is the mean, or the unanimous result, of the evaluators'. */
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
  result?: MandatoryResult | null;
  rationale?: string | null;
  evidence?: RecordRefIn[];
}

/** Every score without its text: one row per option and one column per criterion. */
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
  criterion_ids: string[];
  criterion_kinds: CriterionKind[];
  weights: number[];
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
  criterion_kind: CriterionKind | null;
  option_label: string | null;
  score: string | null;
  result: MandatoryResult | null;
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
  result: MandatoryResult | null;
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
  kind: CriterionKind;
  lowest: string | null;
  highest: string | null;
  mean: string | null;
  spread: string | null;
  unanimous_result: MandatoryResult | null;
  /** The scores differ by the threshold or more, or the results are not the same. */
  is_marked: boolean;
  is_agreed: boolean;
  agreed_score: string | null;
  agreed_result: MandatoryResult | null;
  agreed_rationale: string | null;
  proposed_score: string | null;
  proposed_result: MandatoryResult | null;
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
