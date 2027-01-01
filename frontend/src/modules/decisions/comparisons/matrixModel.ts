/**
 * Module: modules/decisions/comparisons/matrixModel
 *
 * What the evaluation matrix and the weights calculate in the browser, without drawing anything: a cell's value as text, whether
 * it can be stored, the trial result of unsaved changes, and what a save sends.
 *
 * Design decisions: a value is text while it is edited, so an incomplete number is never lost, and an empty text clears the value.
 * The trial result is `utils/assessment`, which gives the server's result for the same values.
 *
 * External dependencies: `utils/assessment`.
 */
import { rankItems, type AssessmentItemResult, type AssessmentValue } from "../../../utils/assessment";
import type { MandatoryResult, ScoreEntry, ScoreGrid } from "./partTypes";
import { amount, OPTION_STATE_LABEL, type CriterionKind, type OptionState } from "./types";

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
  return typeof value === "number" || /^\d/.test(value) ? String(Number(value)) : value;
}

/**
 * Why a score cannot be stored.
 *
 * @param value The text of the score.
 * @param scale The lowest and highest score.
 * @returns A short sentence, or null for a score that can be stored and for none.
 */
export function scoreProblem(value: string, scale: { min: number; max: number }): string | null {
  if (value === "") return null;
  const score = Number(value);
  if (!Number.isFinite(score) || score < scale.min || score > scale.max) return `Between ${scale.min} and ${scale.max}`;
  return /\.\d{4,}$/.test(value) ? "At most 3 decimal places" : null;
}

/** The value of every cell by `cellKey`, as text. */
export function gridValues(grid: ScoreGrid): Map<string, string> {
  return new Map(grid.option_ids.flatMap((option, row) => (
    grid.criterion_ids.map((criterion, column) => [cellKey(option, criterion), valueText(grid.values[row]?.[column])] as const)
  )));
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
  const rowOf = new Map(grid.option_ids.map((id, row) => [id, row]));
  const columnOf = new Map(grid.criterion_ids.map((id, column) => [id, column]));
  const kindOf = new Map(grid.criterion_ids.map((id, column) => [id, grid.criterion_kinds[column]]));
  const value = (option: string, criterion: string): AssessmentValue => {
    const edit = edits[cellKey(option, criterion)];
    if (edit === undefined) return grid.values[rowOf.get(option) ?? -1]?.[columnOf.get(criterion) ?? -1] ?? null;
    if (edit.value === "") return null;
    return kindOf.get(criterion) === "weighted" ? Number(edit.value) : edit.value;
  };
  try {
    const criteria = grid.criterion_ids.map((key, column) => ({
      key, kind: grid.criterion_kinds[column], weight: weights?.[key] ?? grid.weights[column],
    }));
    return new Map(rankItems(grid.option_ids, criteria, value).map((result) => [result.key, result]));
  } catch {
    return null;
  }
}

/** A result in one line: "Rank 1 · 4.25", "Rank 1 (was 2) · 4.25", "Ruled out". */
export function resultLine(
  result: { state: OptionState; rank: number | null; total: number | string | null } | undefined, was?: number | null,
): string {
  if (!result) return "";
  if (result.rank === null) return OPTION_STATE_LABEL[result.state];
  const moved = was !== undefined && was !== result.rank ? ` (was ${was ?? "not ranked"})` : "";
  return `Rank ${result.rank}${moved} · ${amount(result.total)}`;
}

/** What a save sends for the unsaved cells. */
export function scoreEntries(edits: CellEdits, kindOf: (criterionId: string) => CriterionKind | undefined): ScoreEntry[] {
  return Object.entries(edits).map(([key, { value }]) => {
    const [option_id, criterion_id] = partsOf(key);
    return kindOf(criterion_id) === "mandatory"
      ? { option_id, criterion_id, result: value === "" ? null : value as MandatoryResult }
      : { option_id, criterion_id, score: value === "" ? null : value };
  });
}
