/**
 * Module: modules/decisions/comparisons/matrixModel
 *
 * What the evaluation matrix and the weights calculate in the browser, without drawing anything: a cell's value as text, whether
 * it can be stored, the trial result of unsaved changes, and what a save sends.
 *
 * Design decisions: a value is text while it is edited, so an incomplete number is never lost, and an empty text clears the value.
 * The trial result is `utils/assessment`, which gives the server's result for the same values.
 *
 * A text is edited only in a dialog, so the matrix knows no more of it than that it is there.
 *
 * External dependencies: `utils/assessment`, `utils/markdownPlain`.
 */
import {
  assessmentPoints, rankItems, type AssessmentCriterion, type AssessmentItemResult, type AssessmentScale, type AssessmentValue,
} from "../../../utils/assessment";
import { markdownPlainText } from "../../../utils/markdownPlain";
import { ASSESSMENT_RESULT_LABEL } from "./partTypes";
import type { AssessmentResult, Cell, ScoreEntry, ScoreGrid } from "./partTypes";
import { amount, OPTION_STATE_LABEL, type CriterionType, type OptionState } from "./types";

/** The most characters of a text that a table or cell shows. */
const SHOWN_TEXT = 300;

/** One unsaved change: the new value and the value it replaces. */
export interface CellEdit {
  value: string;
  base: string;
}

/** Unsaved changes by `cellKey`. */
export type CellEdits = Record<string, CellEdit>;

export const cellKey = (optionId: string, criterionId: string) => `${optionId}:${criterionId}`;
const partsOf = (key: string) => key.split(":") as [string, string];

/** A stored value as the matrix shows it: a number without trailing zeros, a result's key, or an empty text. */
export function valueText(value: number | string | null | undefined): string {
  if (value === null || value === undefined) return "";
  return typeof value === "number" || /^-?\d/.test(value) ? String(Number(value)) : value;
}

/**
 * Why a score cannot be stored.
 *
 * @param value The text of the score.
 * @param scale The lowest and highest score.
 * @returns A short sentence, or null for a score that can be stored and for none.
 */
export function scoreProblem(value: string, scale: AssessmentScale): string | null {
  if (value === "") return null;
  const score = Number(value);
  if (!Number.isFinite(score) || score < scale.min || score > scale.max) return `Between ${scale.min} and ${scale.max}`;
  return /\.\d{4,}$/.test(value) ? "At most 3 decimal places" : null;
}

/** What a stored cell or an evaluator's value holds, by the criterion's type. */
export type CellValue = Pick<Cell, "score" | "result" | "text_value" | "number_value">;

/** A stored value as its field holds it: the whole text of a Text. */
export function fieldText(type: CriterionType, held: CellValue): string {
  if (type === "text") return held.text_value ?? "";
  return valueText(type === "scale" ? held.score : type === "number" ? held.number_value : held.result);
}

/** A stored value as the matrix keeps it, where a text is only said to be given. */
export function cellText(held: CellValue): string {
  return held.text_value ? "given" : valueText(held.result ?? held.score ?? held.number_value);
}

/** Why a value cannot be stored under a criterion of this type, or null. `scale` is the criterion's. */
export function valueProblem(type: CriterionType, value: string, scale: AssessmentScale): string | null {
  if (type === "scale") return scoreProblem(value, scale);
  if (type !== "number" || value === "") return null;
  if (!Number.isFinite(Number(value)) || Math.abs(Number(value)) >= 1e12) return "At most 12 digits before the decimal point";
  return /\.\d{7,}$/.test(value) ? "At most 6 decimal places" : null;
}

/** The field of a request that stores a value; an empty text clears it. */
export function valueEntry(type: CriterionType, value: string): Pick<ScoreEntry, "score" | "result" | "text_value" | "number_value"> {
  const held = value.trim() === "" ? null : value;
  if (type === "scale") return { score: held };
  if (type === "pass_fail") return { result: held as AssessmentResult | null };
  return type === "text" ? { text_value: held } : { number_value: held };
}

/** A value in words on one line, with the unit of a number; an empty text for none. */
export function valueWords(held: CellValue, unit?: string | null): string {
  if (held.result) return ASSESSMENT_RESULT_LABEL[held.result];
  if (held.text_value) return markdownPlainText(held.text_value, { math: true, limit: SHOWN_TEXT });
  if (held.number_value !== null) return [amount(held.number_value, 6), unit].filter(Boolean).join(" ");
  return valueText(held.score);
}

/** The value of every cell by `cellKey`, as text. */
export function gridValues(grid: ScoreGrid): Map<string, string> {
  return new Map(grid.option_ids.flatMap((option, row) => (
    grid.criteria.map((criterion, column) => [cellKey(option, criterion.id), valueText(grid.values[row]?.[column])] as const)
  )));
}

/** The criteria of a grid as the calculation takes them, with other weights where `weights` has one. */
const calculated = (grid: ScoreGrid, weights?: Record<string, number>): AssessmentCriterion[] => grid.criteria.map((c) => ({
  key: c.id, type: c.criterion_type, weight: c.is_weighted ? weights?.[c.id] ?? c.weight : null, isMandatory: c.is_mandatory,
  minimum: c.minimum_score, scale: c.scale_min === null || c.scale_max === null ? null : { min: c.scale_min, max: c.scale_max },
  inPairs: c.is_in_pairs, passScore: c.pass_score, failScore: c.fail_score, numberScoring: c.number_scoring,
}));

/** Reads a value of the grid, or the unsaved one in its place. */
function valueReader(grid: ScoreGrid, edits: CellEdits) {
  const rowOf = new Map(grid.option_ids.map((id, row) => [id, row]));
  const columnOf = new Map(grid.criteria.map(({ id }, column) => [id, column]));
  const typeOf = new Map(grid.criteria.map((c) => [c.id, c.criterion_type]));
  return (option: string, criterion: string): AssessmentValue => {
    const edit = edits[cellKey(option, criterion)];
    if (edit === undefined) return grid.values[rowOf.get(option) ?? -1]?.[columnOf.get(criterion) ?? -1] ?? null;
    if (edit.value === "") return null;
    return typeOf.get(criterion) === "pass_fail" ? edit.value : Number(edit.value);
  };
}

const scaleOfGrid = (grid: ScoreGrid) => ({ min: grid.scale_min, max: grid.scale_max });

/** What each number scores on the scale of its criterion, by criterion and option, with the unsaved values. */
export function numberPoints(grid: ScoreGrid, edits: CellEdits = {}): Map<string, Map<string, number>> {
  return assessmentPoints(grid.option_ids, calculated(grid).filter((c) => c.type === "number"), valueReader(grid, edits), scaleOfGrid(grid));
}

/** By Number criterion scored by order: the options of `result` that are ruled out and alone hold the best or the worst number. */
export function ruledOutExtremes(grid: ScoreGrid, result: Map<string, AssessmentItemResult>): Record<string, string[]> {
  const read = valueReader(grid, {});
  return Object.fromEntries(grid.criteria.flatMap(({ id, is_weighted: isWeighted, number_scoring: scoring }) => {
    if (!isWeighted || scoring?.method !== "order") return [];
    const held = grid.option_ids.flatMap((option) => {
      const number = read(option, id);
      return typeof number === "number" ? [{ option, number, isRuledOut: result.get(option)?.state === "ruled_out" }] : [];
    }).sort((a, b) => a.number - b.number);
    const remaining = new Set(held.filter((entry) => !entry.isRuledOut).map((entry) => entry.number));
    const ends = [held[0]?.number, held[held.length - 1]?.number].filter((number) => number !== undefined && !remaining.has(number));
    const options = held.filter((entry) => ends.includes(entry.number)).map((entry) => entry.option);
    return options.length > 0 ? [[id, options]] : [];
  }));
}

/**
 * The result of the grid with other scores or weights.
 *
 * @param grid Every stored score.
 * @param edits Unsaved scores.
 * @param weights Weights by criterion to use in place of the stored ones.
 * @returns The result by option, or null while the weights give none.
 */
export function trialResult(grid: ScoreGrid, edits: CellEdits = {}, weights?: Record<string, number>): Map<string, AssessmentItemResult> | null {
  try {
    return new Map(rankItems(grid.option_ids, calculated(grid, weights), valueReader(grid, edits), scaleOfGrid(grid)).map((result) => [result.key, result]));
  } catch {
    return null;
  }
}

/** A total with the highest possible one: "3.8 / 5 (76%)"; a dash for none. */
export function totalText(total: number | string | null, scale: AssessmentScale): string {
  return total === null ? "—" : `${amount(total)} / ${scale.max} (${amount((Number(total) * 100) / scale.max, 0)}%)`;
}

/** A result in one line: "Rank 1 · 4.25 / 5 (85%)", "Rank 1 (was 2) · 4.25 / 5 (85%)", "Ruled out". `scale` is the comparison's. */
export function resultLine(
  result: { state: OptionState; rank: number | null; total: number | string | null } | undefined, scale: AssessmentScale, was?: number | null,
): string {
  if (!result) return "";
  if (result.rank === null) return OPTION_STATE_LABEL[result.state];
  const moved = was !== undefined && was !== result.rank ? ` (was ${was ?? "not ranked"})` : "";
  return `Rank ${result.rank}${moved} · ${totalText(result.total, scale)}`;
}

/** What decides whether a value can be stored under a criterion: its type and its scale; undefined for a criterion that no longer exists. */
export type RuleOf = (criterionId: string) => { type: CriterionType; scale: AssessmentScale } | undefined;

/** Whether a cell's unsaved value cannot be stored. A criterion that no longer exists has no problem, because its changes are dropped. */
export function isBadEdit(key: string, value: string, ruleOf: RuleOf): boolean {
  const rule = ruleOf(partsOf(key)[1]);
  return rule !== undefined && valueProblem(rule.type, value, rule.scale) !== null;
}

/** What a save sends for the unsaved cells. */
export function scoreEntries(edits: CellEdits, ruleOf: RuleOf): ScoreEntry[] {
  return Object.entries(edits).map(([key, { value }]) => {
    const [option_id, criterion_id] = partsOf(key);
    return { option_id, criterion_id, ...valueEntry(ruleOf(criterion_id)?.type ?? "scale", value) };
  });
}
