/**
 * Module: modules/decisions/comparisons/cellView
 *
 * How a stored cell, with its unsaved change if there is one, is shown in the evaluation matrix.
 *
 * External dependencies: none.
 */
import type { MatrixCellView } from "./AssessmentMatrix";
import { scoreProblem, type CellEdit } from "./matrixModel";
import type { Cell } from "./partTypes";
import type { Criterion } from "./types";

/** The state of a stored value in a few words, or null for an ordinary one. */
function noteOf(cell: Cell): string | null {
  if (cell.is_proposed) return "Proposed by AI";
  if (cell.needs_reassessment_since) return "To be confirmed";
  if (cell.is_provisional) return "Not agreed";
  return cell.is_derived ? "From pairs" : null;
}

/**
 * @param criterion The cell's criterion, which decides how its value is entered.
 * @param value The stored value as text.
 * @param cell The stored cell with its texts; undefined until it is read.
 * @param edit The unsaved change, if any.
 * @param editable Whether the value can be typed in the matrix.
 * @param scale The lowest and highest score.
 */
export function cellView(
  criterion: Criterion, value: string, cell: Cell | undefined, edit: CellEdit | undefined, editable: boolean, scale: { min: number; max: number },
): MatrixCellView {
  const mandatory = criterion.kind === "mandatory";
  const control = !editable || (!mandatory && criterion.score_method === "pairwise") ? "text" : mandatory ? "result" : "score";
  const shown = edit?.value ?? value;
  return {
    value: shown, control, isChanged: edit !== undefined, problem: control === "score" ? scoreProblem(shown, scale) : null,
    note: edit || !cell ? null : noteOf(cell),
    hasDetails: cell !== undefined && (Boolean(cell.rationale) || cell.evidence.length > 0 || cell.hidden_evidence > 0),
  };
}

/** A cell nothing has been recorded for. */
export function emptyCell(criterionId: string): Cell {
  return {
    criterion_id: criterionId, score: null, result: null, is_derived: false, rationale: null, needs_reassessment_since: null, is_provisional: false,
    evidence: [], hidden_evidence: 0, basis: null, is_proposed: false, recorded_by_name: null, recorded_at: null, confirmed_by_name: null,
    confirmed_at: null,
  };
}

/** The line under a criterion's name: its kind, or its share of the weight and how it is scored. */
export function criterionLine(criterion: Criterion): string {
  if (criterion.kind === "mandatory") return "Mandatory";
  const share = criterion.share === null ? "Weighted" : `${Number(criterion.share.toFixed(1))}% of the weight`;
  return criterion.score_method === "pairwise" ? `${share} · in pairs` : share;
}

/** What is asked about two options under a criterion. */
export const optionQuestion = (criterion: Criterion) => `Which option does better under "${criterion.label}"?`;
