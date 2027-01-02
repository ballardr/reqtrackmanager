/**
 * Module: modules/decisions/comparisons/cellView
 *
 * How a stored cell, with its unsaved change if there is one, is shown in the evaluation matrix.
 *
 * External dependencies: none beyond the shapes of `utils/assessment`.
 */
import type { AssessmentScale } from "../../../utils/assessment";
import type { MatrixCellView } from "./AssessmentMatrix";
import { valueProblem, valueWords, type CellEdit } from "./matrixModel";
import { ASSESSMENT_RESULT_LABEL } from "./partTypes";
import type { AssessmentResult, Cell } from "./partTypes";
import { amount } from "./types";
import type { Criterion } from "./types";

/** What a stored or unsaved number scores ("Scores 4"), or null where it does not count. */
const pointsText = (points: number | string | null | undefined) => (points === null || points === undefined ? null : `Scores ${amount(points)}`);

/** The state of a stored value in a few words, or null for an ordinary one. */
function stateOf(cell: Cell): string | null {
  if (cell.is_proposed) return "Proposed by AI";
  if (cell.needs_reassessment_since) return "To be confirmed";
  if (cell.is_provisional) return "Not agreed";
  return cell.is_derived ? "From pairs" : null;
}

/** A value that is read in its cell. A text is there before its words are read from the server. */
function readValue(criterion: Criterion, held: string, cell: Cell | undefined): string {
  if (held === "") return "";
  if (criterion.criterion_type === "text") return cell ? valueWords(cell) : "…";
  return ASSESSMENT_RESULT_LABEL[held as AssessmentResult] ?? held;
}

/**
 * @param criterion The cell's criterion, which decides how its value is entered.
 * @param value The stored value as the matrix keeps it.
 * @param cell The stored cell with its texts; undefined until it is read.
 * @param edit The unsaved change, if any.
 * @param editable Whether the value can be typed in the matrix.
 * @param scale The scale of the criterion.
 * @param points What the number shown scores; left out where only the stored cell says it.
 */
export function cellView(
  criterion: Criterion, value: string, cell: Cell | undefined, edit: CellEdit | undefined, editable: boolean, scale: AssessmentScale,
  points: number | string | null = edit ? null : cell?.points ?? null,
): MatrixCellView {
  const type = criterion.criterion_type;
  const isRead = !editable || type === "text" || criterion.score_method === "pairwise";
  const control = isRead ? "text" : type === "pass_fail" ? "result" : type === "number" ? "number" : "score";
  const held = edit?.value ?? value;
  return {
    value: isRead ? readValue(criterion, held, cell) : held, control, isChanged: edit !== undefined,
    problem: isRead ? null : valueProblem(type, held, scale), scale,
    note: [pointsText(points), edit || !cell ? null : stateOf(cell)].filter(Boolean).join(" · ") || null,
    hasDetails: cell !== undefined && (Boolean(cell.rationale) || cell.evidence.length > 0 || cell.hidden_evidence > 0),
  };
}

/** A cell nothing has been recorded for. */
export function emptyCell(criterionId: string): Cell {
  return {
    criterion_id: criterionId, score: null, result: null, text_value: null, number_value: null, points: null, is_derived: false, rationale: null, needs_reassessment_since: null, is_provisional: false,
    evidence: [], hidden_evidence: 0, basis: null, is_proposed: false, recorded_by_name: null, recorded_at: null, confirmed_by_name: null,
    confirmed_at: null,
  };
}

/** The line under a criterion's name: what it requires, its share of the weight, its unit, a scale of its own and how it is scored. */
export function criterionLine(criterion: Criterion): string {
  const { is_mandatory: isMandatory, minimum_score: minimum, is_weighted: isWeighted, share, unit } = criterion;
  const parts = [
    isMandatory && (minimum === null ? "Mandatory" : `At least ${amount(minimum, 3)}`),
    isWeighted && (share === null ? "Weighted" : `${Number(share.toFixed(1))}% of the weight`),
    unit, criterion.scale_min !== null && criterion.scale_max !== null && `${criterion.scale_min} to ${criterion.scale_max}`, criterion.score_method === "pairwise" && "in pairs",
  ].filter(Boolean);
  return parts.length > 0 ? parts.join(" · ") : "For information";
}

/** What is asked about two options under a criterion. */
export const optionQuestion = (criterion: Criterion) => `Which option does better under "${criterion.label}"?`;
