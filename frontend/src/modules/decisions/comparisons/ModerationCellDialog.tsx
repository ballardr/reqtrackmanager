/**
 * Module: modules/decisions/comparisons/ModerationCellDialog
 *
 * One option under one criterion in moderation: what each evaluator gave, and the agreed score with its rationale.
 *
 * Design decisions: the mean, or the result or number every evaluator gave, is offered as the agreed value only where the evaluators are
 * close; where they differ, and for a text, the person enters what was agreed. The server applies the same rule for when a rationale is needed.
 *
 * External dependencies: `Modal`, `EvaluatorValues`.
 */
import { FormActions } from "../../../components/FormActions";
import { TextAreaField } from "../../../components/FormFields";
import { MarkdownSummary } from "../../../components/MarkdownSummary";
import { Modal } from "../../../components/Modal";
import { Notice } from "../../../components/Notice";
import { RecordField } from "../../../components/RecordDetailParts";
import { CellValueField } from "./CellValueField";
import { EvaluatorValues } from "./EvaluatorValues";
import { COMPARISONS_HELP } from "./help";
import { fieldText, valueEntry, valueProblem, valueText, valueWords } from "./matrixModel";
import { agreedValue, proposedValue, spreadText } from "./partText";
import type { ModerationCell, ScoreEntry } from "./partTypes";
import { useStoredField } from "./useStoredField";

/** The result or number every evaluator gave, or the mean of their scores; an empty text where there is none, as for texts. */
function commonValue(cell: ModerationCell): string {
  if (cell.criterion_type === "pass_fail") return cell.unanimous_result ?? "";
  if (cell.criterion_type === "number") return valueText(cell.unanimous_number);
  return cell.mean === null ? "" : String(Number(Number(cell.mean).toFixed(3)));
}

/** The value the form opens with. */
function startValue(cell: ModerationCell): string {
  const agreed = fieldText(cell.criterion_type, agreedValue(cell));
  return agreed !== "" || cell.is_marked ? agreed : commonValue(cell);
}

/** Whether the agreed value needs a rationale: the evaluators differ, or the value is not one between theirs. A text needs none. */
function needsRationale(cell: ModerationCell, value: string): boolean {
  if (value === "" || cell.criterion_type === "text") return false;
  if (cell.is_marked) return true;
  if (cell.criterion_type !== "scale") return commonValue(cell) !== "" && value !== commonValue(cell);
  return cell.lowest !== null && cell.highest !== null && (Number(value) < Number(cell.lowest) || Number(value) > Number(cell.highest));
}

/**
 * @param projectId The comparison's project.
 * @param cell The cell.
 * @param nameOf The name of an evaluator.
 * @param showsIndividual Whether the reader is shown each evaluator's score.
 * @param scale The lowest and highest score.
 * @param editable Whether the person may record the agreed value.
 * @param error The message of the last refused save.
 * @param onSave Receives the agreed value and its rationale.
 * @param onCompare Opens the agreed pairwise comparison of the criterion; left out for one that is not scored in pairs.
 * @param onClose Closes the dialog.
 */
export function ModerationCellDialog({ projectId, cell, nameOf, showsIndividual, scale, editable, error, onSave, onCompare, onClose }: {
  projectId: string;
  cell: ModerationCell;
  nameOf: (evaluatorId: string) => string;
  showsIndividual: boolean;
  scale: { min: number; max: number };
  editable: boolean;
  error?: string | null;
  onSave: (entry: ScoreEntry) => void;
  onCompare?: () => void;
  onClose: () => void;
}) {
  const type = cell.criterion_type;
  const [value, setValue] = useStoredField(startValue(cell));
  const [rationale, setRationale] = useStoredField(cell.agreed_rationale ?? "");
  const problem = valueProblem(type, value, scale);
  const reasonNeeded = needsRationale(cell, value);
  const proposed = valueWords(proposedValue(cell), cell.unit);
  return (
    <Modal title={`${cell.option_label}: ${cell.criterion_label}`} onClose={onClose} size="lg">
      <div className="stack">
        {cell.is_marked && <Notice tone="warning" title="To discuss">{type === "scale" ? "The evaluators differ by the threshold or more." : "The evaluators did not give the same value."}</Notice>}
        {spreadText(cell) && <span>{spreadText(cell)}</span>}
        {showsIndividual
          ? <EvaluatorValues values={cell.values} unit={cell.unit} nameOf={nameOf} projectId={projectId} />
          : <p className="text-muted">Each evaluator's value is shown to moderators, editors and evaluators.</p>}
        {proposed !== "" && (
          <Notice tone="warning" title="Agreed value proposed by AI">
            {cell.proposed_text ? <MarkdownSummary text={cell.proposed_text} math lines={6} /> : proposed}
            {cell.proposed_rationale && <MarkdownSummary text={cell.proposed_rationale} math lines={4} />}
          </Notice>
        )}
        {!editable ? (
          <>
            {cell.agreed_text ? <RecordField markdown label="Agreed value" value={cell.agreed_text} />
              : <RecordField label="Agreed value" value={valueWords(agreedValue(cell), cell.unit) || "Not agreed"} />}
            {cell.agreed_rationale && <RecordField markdown label="Rationale" value={cell.agreed_rationale} />}
          </>
        ) : (
          <>
            <CellValueField agreed type={type} unit={cell.unit} scale={scale} value={value} onChange={setValue} />
            {onCompare && <div><button type="button" className="btn btn-sm" onClick={onCompare}>Compare options in pairs…</button></div>}
            <TextAreaField
              markdown="math" required={reasonNeeded} help={COMPARISONS_HELP.agreedRationale} label="Rationale" value={rationale} onChange={setRationale}
            />
            <FormActions
              error={error} onCancel={onClose} saveLabel="Agree" saveDisabled={value.trim() === "" || problem !== null || (reasonNeeded && !rationale.trim())}
              onSave={() => onSave({
                option_id: cell.option_id, criterion_id: cell.criterion_id, rationale: rationale || null,
                ...valueEntry(type, value),
              })}
            />
          </>
        )}
      </div>
    </Modal>
  );
}
