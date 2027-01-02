/**
 * Module: modules/decisions/comparisons/partText
 *
 * What the dialogs of a comparison's parts share without drawing anything: an evaluator's value and the spread of several in
 * words, and the records chosen for a part while it is edited.
 *
 * External dependencies: none.
 */
import type { PickedRecord } from "../../../components/RecordPickerDialog";
import { valueWords } from "./matrixModel";
import type { CellValue } from "./matrixModel";
import type { ModerationCell } from "./partTypes";
import { amount } from "./types";
import type { PartReference } from "./types";

/** A value in words, or a dash for none. */
export const evaluatorValueText = (value: CellValue, unit?: string | null) => valueWords(value, unit) || "–";

/** The agreed value of a cell in moderation, and the one proposed for it. */
export const agreedValue = (cell: ModerationCell): CellValue => ({
  score: cell.agreed_score, result: cell.agreed_result, text_value: cell.agreed_text, number_value: cell.agreed_number,
});
export const proposedValue = (cell: ModerationCell): CellValue => ({
  score: cell.proposed_score, result: cell.proposed_result, text_value: cell.proposed_text, number_value: cell.proposed_number,
});

/** The mean and range of the evaluators' scores in one line; null for other values. */
export function spreadText(cell: ModerationCell): string | null {
  if (cell.mean === null) return null;
  return `Mean ${amount(cell.mean)}, from ${amount(cell.lowest)} to ${amount(cell.highest)}, on a scale of ${cell.scale_min} to ${cell.scale_max}`;
}

/** A record chosen for a part, readable by the person who edits it. */
export interface ChosenRecord {
  type: string;
  id: string;
  /** Absent for a record just picked, whose code the picker gave already written out. */
  reference?: PartReference;
  /** What it is called, for a record just picked. */
  label: string;
}

/** The readable records of a part as the edit field holds them. */
export function chosenFrom(references: readonly PartReference[]): ChosenRecord[] {
  return references.flatMap((reference) => (
    reference.record_type && reference.record_id
      ? [{ type: reference.record_type, id: reference.record_id, reference, label: reference.title ?? reference.unique_code ?? "" }]
      : []
  ));
}

/** Records just picked as the edit field holds them. */
export const chosenFromPicker = (records: PickedRecord[]): ChosenRecord[] => (
  records.map(({ type, id, code, title }) => ({ type, id, label: [code, title].filter(Boolean).join(" ") }))
);
