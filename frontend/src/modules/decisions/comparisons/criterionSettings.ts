/**
 * Module: modules/decisions/comparisons/criterionSettings
 *
 * The type of an evaluation criterion and the settings that go with it, without drawing anything: which settings a type uses, what
 * a new criterion starts with, and why settings cannot be stored.
 *
 * Design decisions: mirrors `criterion_problem` of `backend/app/services/assessment.py`. A setting the type does not use is left out
 * when it is sent, not when the type is chosen, so a type chosen by mistake loses nothing.
 *
 * External dependencies: none.
 */
import { scoreProblem, valueText } from "./matrixModel";
import { amount } from "./types";
import type { Criterion, CriterionType, ScoreMethod } from "./types";

export interface CriterionSettings {
  criterion_type: CriterionType;
  score_method: ScoreMethod;
  is_mandatory: boolean;
  /** The lowest score that meets a mandatory Scale criterion. */
  minimum_score: string | null;
  is_weighted: boolean;
  /** For a Text or Number: each evaluator gives the value, in place of one entered once. */
  given_by_evaluators: boolean;
  unit: string | null;
}

/** Whether options are judged under the type. A text and a number state facts and never enter the total. */
export const isJudged = (type: CriterionType) => type === "scale" || type === "pass_fail";

/** Whether the value of a criterion is entered once by those who edit the comparison, and not by its evaluators. */
export const isEnteredOnce = (c: Pick<CriterionSettings, "criterion_type" | "given_by_evaluators">) => (
  !isJudged(c.criterion_type) && !c.given_by_evaluators
);

/** What a new criterion of a type starts with. */
export const usualSettings = (type: CriterionType): CriterionSettings => ({
  criterion_type: type, score_method: "scale", is_mandatory: type === "pass_fail", minimum_score: null, is_weighted: type === "scale",
  given_by_evaluators: false, unit: null,
});

/** The settings of a stored criterion, or of a template's. */
export const settingsOf = (c: CriterionSettings): CriterionSettings => ({
  criterion_type: c.criterion_type, score_method: c.score_method, is_mandatory: c.is_mandatory, minimum_score: valueText(c.minimum_score) || null,
  is_weighted: c.is_weighted, given_by_evaluators: c.given_by_evaluators, unit: c.unit,
});

/** The settings with only what the type uses. */
export function usedSettings(s: CriterionSettings): CriterionSettings {
  const judged = isJudged(s.criterion_type);
  return {
    criterion_type: s.criterion_type, is_mandatory: s.is_mandatory, is_weighted: judged && s.is_weighted,
    score_method: s.criterion_type === "scale" ? s.score_method : "scale",
    minimum_score: s.criterion_type === "scale" && s.is_mandatory ? s.minimum_score : null,
    given_by_evaluators: !judged && s.given_by_evaluators, unit: s.criterion_type === "number" ? s.unit?.trim() || null : null,
  };
}

/** Why the minimum score cannot be stored, an empty text while it is only missing, or null. */
export function minimumProblem(s: CriterionSettings, scale: { min: number; max: number }): string | null {
  if (s.criterion_type !== "scale" || !s.is_mandatory) return null;
  return s.minimum_score ? scoreProblem(s.minimum_score, scale) : "";
}

/** Whether a criterion is mandatory, with its minimum: "No", "Yes", "Yes, at least 3". */
export function mandatoryText(c: Pick<Criterion, "is_mandatory" | "minimum_score">): string {
  if (!c.is_mandatory) return "No";
  return c.minimum_score === null ? "Yes" : `Yes, at least ${amount(c.minimum_score, 3)}`;
}
