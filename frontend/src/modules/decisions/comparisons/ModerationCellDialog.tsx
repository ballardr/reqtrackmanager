/**
 * Module: modules/decisions/comparisons/ModerationCellDialog
 *
 * One option under one criterion in moderation: what each evaluator gave, and the agreed score with its rationale.
 *
 * Design decisions: the mean, or the result every evaluator gave, is offered as the agreed value only where the evaluators are
 * close; where they differ, the person enters what was agreed. The server applies the same rule for when a rationale is needed.
 *
 * External dependencies: `Modal`, `EvaluatorValues`.
 */
import { FormActions } from "../../../components/FormActions";
import { TextAreaField, TextField } from "../../../components/FormFields";
import { LabeledSelect } from "../../../components/LabeledSelect";
import { Modal } from "../../../components/Modal";
import { Notice } from "../../../components/Notice";
import { RecordField } from "../../../components/RecordDetailParts";
import { labelOptions } from "../../../utils/labelOptions";
import { EvaluatorValues } from "./EvaluatorValues";
import { COMPARISONS_HELP } from "./help";
import { scoreProblem, valueText } from "./matrixModel";
import { spreadText } from "./partText";
import { MANDATORY_RESULT_LABEL } from "./partTypes";
import type { MandatoryResult, ModerationCell, ScoreEntry } from "./partTypes";
import { useStoredField } from "./useStoredField";

const VALUE_WIDTH = "14rem";

/** The value the form opens with. */
function startValue(cell: ModerationCell): string {
  const agreed = valueText(cell.agreed_result ?? cell.agreed_score);
  if (agreed !== "" || cell.is_marked) return agreed;
  return cell.kind === "mandatory" ? cell.unanimous_result ?? "" : cell.mean === null ? "" : String(Number(Number(cell.mean).toFixed(3)));
}

/** Whether the agreed value needs a rationale: the evaluators differ, or the value is not one between theirs. */
function needsRationale(cell: ModerationCell, value: string): boolean {
  if (value === "") return false;
  if (cell.is_marked) return true;
  if (cell.kind === "mandatory") return cell.unanimous_result !== null && value !== cell.unanimous_result;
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
  const mandatory = cell.kind === "mandatory";
  const [value, setValue] = useStoredField(startValue(cell));
  const [rationale, setRationale] = useStoredField(cell.agreed_rationale ?? "");
  const problem = mandatory ? null : scoreProblem(value, scale);
  const reasonNeeded = needsRationale(cell, value);
  const agreed = valueText(cell.agreed_result ?? cell.agreed_score);
  const proposed = valueText(cell.proposed_result ?? cell.proposed_score);
  return (
    <Modal title={`${cell.option_label}: ${cell.criterion_label}`} onClose={onClose} size="lg">
      <div className="stack">
        {cell.is_marked && <Notice tone="warning" title="To discuss">The evaluators differ by the threshold or more.</Notice>}
        {spreadText(cell) && <span>{spreadText(cell)}</span>}
        {showsIndividual
          ? <EvaluatorValues values={cell.values} nameOf={nameOf} projectId={projectId} />
          : <p className="text-muted">Each evaluator's score is shown to moderators, editors and evaluators.</p>}
        {proposed !== "" && (
          <Notice tone="warning" title="Agreed value proposed by AI">
            {mandatory ? MANDATORY_RESULT_LABEL[proposed as MandatoryResult] : proposed}{cell.proposed_rationale && `: ${cell.proposed_rationale}`}
          </Notice>
        )}
        {!editable ? (
          <>
            <RecordField label="Agreed value" value={agreed === "" ? "Not agreed" : mandatory ? MANDATORY_RESULT_LABEL[agreed as MandatoryResult] : agreed} />
            {cell.agreed_rationale && <RecordField markdown label="Rationale" value={cell.agreed_rationale} />}
          </>
        ) : (
          <>
            {mandatory ? (
              <LabeledSelect
                required fixedWidth={VALUE_WIDTH} help={COMPARISONS_HELP.agreedScore} label="Agreed result" placeholder="–" value={value} onChange={setValue}
                options={labelOptions(MANDATORY_RESULT_LABEL)}
              />
            ) : (
              <div style={{ maxWidth: VALUE_WIDTH }}>
                <TextField
                  required help={COMPARISONS_HELP.agreedScore} label={`Agreed score (from ${scale.min} to ${scale.max})`} value={value} onChange={setValue}
                  inputProps={{ type: "number", min: scale.min, max: scale.max, step: "any" }} hint={problem ?? undefined}
                />
              </div>
            )}
            {onCompare && <div><button type="button" className="btn btn-sm" onClick={onCompare}>Compare options in pairs…</button></div>}
            <TextAreaField
              markdown="math" required={reasonNeeded} help={COMPARISONS_HELP.agreedRationale} label="Rationale" value={rationale} onChange={setRationale}
            />
            <FormActions
              error={error} onCancel={onClose} saveLabel="Agree" saveDisabled={value === "" || problem !== null || (reasonNeeded && !rationale.trim())}
              onSave={() => onSave({
                option_id: cell.option_id, criterion_id: cell.criterion_id, rationale: rationale || null,
                ...(mandatory ? { result: value as MandatoryResult } : { score: value }),
              })}
            />
          </>
        )}
      </div>
    </Modal>
  );
}
