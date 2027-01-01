/**
 * Module: modules/decisions/comparisons/partText
 *
 * What the dialogs of a comparison's parts share without drawing anything: an evaluator's value and the spread of several in
 * words, and the records chosen for a part while it is edited.
 *
 * External dependencies: none.
 */
import type { PickedRecord } from "../../../components/RecordPickerDialog";
import { valueText } from "./matrixModel";
import { MANDATORY_RESULT_LABEL } from "./partTypes";
import type { EvaluatorValue, ModerationCell } from "./partTypes";
import { amount } from "./types";
import type { PartReference } from "./types";

/** A value in words. */
export const evaluatorValueText = (value: Pick<EvaluatorValue, "score" | "result">) => (
  value.result ? MANDATORY_RESULT_LABEL[value.result] : valueText(value.score) || "–"
);

/** The mean and range of the evaluators' scores in one line; null for results. */
export function spreadText(cell: ModerationCell): string | null {
  if (cell.mean === null) return null;
  return `Mean ${amount(cell.mean)}, from ${amount(cell.lowest)} to ${amount(cell.highest)}`;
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
