/**
 * Module: modules/decisions/comparisons/criterionSettings
 *
 * The type of an evaluation criterion and the settings that go with it, without drawing anything: which settings a type uses, what
 * a new criterion starts with, and why settings cannot be stored.
 *
 * Design decisions: mirrors `criterion_problem` of `backend/app/services/assessment.py` and the rules of
 * `backend/app/schemas/assessment.py`. A setting the type does not use is left out when it is sent, not when the type is chosen, so a
 * type chosen by mistake loses nothing. Every figure is text while it is edited, so an incomplete one is never lost.
 *
 * External dependencies: `utils/assessment`.
 */
import type { AssessmentScale, NumberScoring, NumberScoringMethod } from "../../../utils/assessment";
import { scoreProblem, valueText } from "./matrixModel";
import { amount } from "./types";
import type { Criterion, CriterionType, ScoreMethod } from "./types";

interface SharedSettings {
  criterion_type: CriterionType;
  score_method: ScoreMethod;
  is_mandatory: boolean;
  /** The lowest score that meets a mandatory Scale criterion. */
  minimum_score: string | null;
  is_weighted: boolean;
  /** For a Text or Number: each evaluator gives the value, in place of one entered once. */
  given_by_evaluators: boolean;
  unit: string | null;
  /** What a pass and a fail count as; null for the highest and the lowest score. */
  pass_score: string | null;
  fail_score: string | null;
  /** How the number of a criterion with a weight becomes a score. */
  number_scoring: NumberScoring | null;
}

/** The settings as the server stores them. */
export interface CriterionSettings extends SharedSettings {
  /** The criterion's own scale; both null while it follows the comparison's. */
  scale_min: number | null;
  scale_max: number | null;
}

/** The settings while they are edited. */
export interface CriterionForm extends SharedSettings {
  /** The ends of the criterion's own scale; null while it follows the comparison's. */
  own_scale: { min: string; max: string } | null;
}

/** The highest score a scale can have. */
export const MAX_SCALE = 10_000;
/** The most ranges one criterion can have, and the fewest. */
export const MAX_RANGES = 20;
export const MIN_RANGES = 2;

/** Whether options are judged under the type. A text and a number state facts. */
export const isJudged = (type: CriterionType) => type === "scale" || type === "pass_fail";

/** Whether the value of a criterion is entered once by those who edit the comparison, and not by its evaluators. */
export const isEnteredOnce = (c: Pick<SharedSettings, "criterion_type" | "given_by_evaluators">) => (
  !isJudged(c.criterion_type) && !c.given_by_evaluators
);

/** Whether the criterion gives a score, so that it can have a scale of its own. */
export const givesScore = (c: Pick<SharedSettings, "criterion_type" | "is_weighted">) => (
  c.criterion_type === "scale" || (c.criterion_type !== "text" && c.is_weighted)
);

/** What a new criterion of a type starts with. */
export const usualSettings = (type: CriterionType): CriterionSettings => ({
  criterion_type: type, score_method: "scale", is_mandatory: type === "pass_fail", minimum_score: null, is_weighted: type === "scale",
  given_by_evaluators: false, unit: null, scale_min: null, scale_max: null, pass_score: null, fail_score: null, number_scoring: null,
});

/** The settings of a stored criterion, or of a template's, for editing. */
export const settingsOf = (c: CriterionSettings): CriterionForm => ({
  criterion_type: c.criterion_type, score_method: c.score_method, is_mandatory: c.is_mandatory, minimum_score: valueText(c.minimum_score) || null,
  is_weighted: c.is_weighted, given_by_evaluators: c.given_by_evaluators, unit: c.unit,
  own_scale: c.scale_min === null || c.scale_max === null ? null : { min: String(c.scale_min), max: String(c.scale_max) },
  pass_score: valueText(c.pass_score) || null, fail_score: valueText(c.fail_score) || null, number_scoring: c.number_scoring,
});

/** The parameters of a chosen method, without those of the others. */
function usedScoring(s: NumberScoring): NumberScoring {
  if (s.method === "ranges") return { method: s.method, ranges: s.ranges };
  if (s.method === "proportion") return { method: s.method, lowest_at: s.lowest_at, highest_at: s.highest_at };
  return { method: s.method, best: s.best, top: s.top, middle: s.middle, bottom: s.bottom };
}

/** The settings with only what the type uses, as they are sent. */
export function usedSettings(s: CriterionForm): CriterionSettings {
  const { criterion_type: type } = s;
  const isWeighted = type !== "text" && s.is_weighted;
  const own = givesScore(s) ? s.own_scale : null;
  const counts = (wanted: CriterionType) => type === wanted && isWeighted;
  return {
    criterion_type: type, is_mandatory: s.is_mandatory, is_weighted: isWeighted,
    score_method: type === "scale" ? s.score_method : "scale",
    minimum_score: type === "scale" && s.is_mandatory ? s.minimum_score : null,
    given_by_evaluators: !isJudged(type) && s.given_by_evaluators, unit: type === "number" ? s.unit?.trim() || null : null,
    scale_min: own && Number(own.min), scale_max: own && Number(own.max),
    pass_score: counts("pass_fail") ? s.pass_score || null : null, fail_score: counts("pass_fail") ? s.fail_score || null : null,
    number_scoring: counts("number") && s.number_scoring ? usedScoring(s.number_scoring) : null,
  };
}

const isWhole = (text: string) => /^\d+$/.test(text);

/** Whether two texts are the ends of a scale. */
export const isScale = (min: string, max: string) => isWhole(min) && isWhole(max) && Number(max) > Number(min) && Number(max) <= MAX_SCALE;

/** What is said under a scale whose ends cannot be used. */
export const SCALE_HINT = "The highest score is a whole number above the lowest, up to 10,000.";

/** The scale the criterion's scores are on, or null while its own is not complete. */
export function scaleIn(s: CriterionForm, scale: AssessmentScale): AssessmentScale | null {
  if (!givesScore(s) || s.own_scale === null) return scale;
  return isScale(s.own_scale.min, s.own_scale.max) ? { min: Number(s.own_scale.min), max: Number(s.own_scale.max) } : null;
}

/** The scale of a stored criterion: its own, or the comparison's. */
export const scaleOf = (c: { scale_min: number | null; scale_max: number | null }, scale: AssessmentScale): AssessmentScale => (
  c.scale_min === null || c.scale_max === null ? scale : { min: c.scale_min, max: c.scale_max }
);

/** Why the minimum score cannot be stored, an empty text while it is only missing, or null. */
export function minimumProblem(s: CriterionForm, scale: AssessmentScale): string | null {
  if (s.criterion_type !== "scale" || !s.is_mandatory) return null;
  return s.minimum_score ? scoreProblem(s.minimum_score, scale) : "";
}

/** Why the scores of a pass and a fail cannot be stored, or null. */
export function resultScoresProblem(s: CriterionForm, scale: AssessmentScale): string | null {
  if (s.criterion_type !== "pass_fail" || !s.is_weighted) return null;
  const problem = scoreProblem(s.pass_score ?? "", scale) ?? scoreProblem(s.fail_score ?? "", scale);
  if (problem) return problem;
  return Number(s.pass_score || scale.max) > Number(s.fail_score || scale.min) ? null : "A pass must score more than a fail.";
}

/** A new range, and the settings a method starts with once it is chosen. What was entered for another method is kept. */
export function startScoring(method: NumberScoringMethod, now: NumberScoring | null, scale: AssessmentScale): NumberScoring {
  return {
    ...now, method,
    ranges: now?.ranges ?? [{ up_to: "", score: "" }, { up_to: null, score: "" }], lowest_at: now?.lowest_at ?? "", highest_at: now?.highest_at ?? "",
    best: now?.best ?? null, top: now?.top ?? String(scale.max), middle: now?.middle ?? amount((scale.min + scale.max) / 2, 3),
    bottom: now?.bottom ?? String(scale.min),
  };
}

const numberProblem = (text: string) => (
  !Number.isFinite(Number(text)) || Math.abs(Number(text)) >= 1e12 || /\.\d{7,}$/.test(text)
    ? "At most 12 digits before the decimal point and 6 after it" : null
);

/** Why the way a number becomes a score cannot be stored, an empty text while something is only missing, or null. */
export function numberScoringProblem(s: CriterionForm, scale: AssessmentScale): string | null {
  if (s.criterion_type !== "number" || !s.is_weighted) return null;
  const scoring = s.number_scoring;
  if (scoring === null) return "";
  const figures = scoring.method === "ranges" ? (scoring.ranges ?? []).flatMap(({ up_to: limit }) => (limit === null ? [] : [limit]))
    : scoring.method === "proportion" ? [scoring.lowest_at ?? "", scoring.highest_at ?? ""] : [];
  const scores = scoring.method === "ranges" ? (scoring.ranges ?? []).map(({ score }) => score)
    : scoring.method === "order" ? [scoring.top ?? "", scoring.middle ?? "", scoring.bottom ?? ""] : [];
  const problem = figures.map(numberProblem).find(Boolean) ?? scores.map((score) => scoreProblem(score, scale)).find(Boolean);
  if (problem) return scores.some((score) => scoreProblem(score, scale) === problem) ? `Each score: ${problem.toLowerCase()}.` : `${problem}.`;
  if ([...figures, ...scores].some((text) => text === "") || (scoring.method === "order" && !scoring.best)) return "";
  if (scoring.method === "ranges" && figures.some((limit, i) => i > 0 && Number(limit) <= Number(figures[i - 1]))) {
    return "Each range has to end above the one before it.";
  }
  if (scoring.method === "proportion" && Number(figures[0]) === Number(figures[1])) return "The two numbers have to be different.";
  if (scoring.method !== "order") return null;
  const [top, middle, bottom] = scores.map(Number);
  return top >= middle && middle >= bottom && top > bottom ? null : "The best number has to score more than the worst, and the others between them.";
}

/** Why the settings cannot be stored, an empty text while something is only missing, or null. */
export function settingsProblem(s: CriterionForm, scale: AssessmentScale): string | null {
  const own = scaleIn(s, scale);
  return own === null ? SCALE_HINT : minimumProblem(s, own) ?? resultScoresProblem(s, own) ?? numberScoringProblem(s, own);
}

const figure = (text: string | null | undefined, unit: string | null) => [amount(text ?? null, 6), unit].filter(Boolean).join(" ");

/** How a number becomes a score, in words: "Up to 10: 4; up to 100: 2; above: 1". */
export function numberScoringText(s: NumberScoring, unit: string | null): string {
  if (s.method === "ranges") {
    const parts = (s.ranges ?? []).map(({ up_to: limit, score }) => `${limit === null ? "above" : `up to ${figure(limit, unit)}`}: ${amount(score, 3)}`);
    return parts.join("; ").replace(/^./, (first) => first.toUpperCase());
  }
  if (s.method === "proportion") {
    return `In proportion: ${figure(s.lowest_at, unit)} gets the lowest score and ${figure(s.highest_at, unit)} the highest`;
  }
  return `By order, the ${s.best} number first: ${amount(s.top ?? null, 3)} for the best, ${amount(s.bottom ?? null, 3)} for the worst, `
    + `${amount(s.middle ?? null, 3)} for the others`;
}

/** Whether a criterion is mandatory, with its minimum: "No", "Yes", "Yes, at least 3". */
export function mandatoryText(c: Pick<Criterion, "is_mandatory" | "minimum_score">): string {
  if (!c.is_mandatory) return "No";
  return c.minimum_score === null ? "Yes" : `Yes, at least ${amount(c.minimum_score, 3)}`;
}
