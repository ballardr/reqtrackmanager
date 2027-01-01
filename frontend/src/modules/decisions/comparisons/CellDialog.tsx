/**
 * Module: modules/decisions/comparisons/CellDialog
 *
 * One option under one criterion: the value with its rationale and the records it rests on.
 *
 * Responsibilities: edit the value, rationale and evidence together and save them at once, or show them to a reader who may not;
 * say who recorded the value, who confirmed it and why it is marked; confirm that a marked value still stands.
 *
 * Design decisions:
 * - It opens with the unsaved value of the cell, if there is one, and saving stores that value with the rationale.
 * - Only what was changed is sent, so a rationale added to a cell never stores an older value with it.
 * - Saving a value an AI client proposed confirms it as the person's own, so no separate step is needed here.
 *
 * External dependencies: `Modal`, `PartReferences`.
 */
import { FormActions } from "../../../components/FormActions";
import { TextAreaField, TextField } from "../../../components/FormFields";
import { LabeledSelect } from "../../../components/LabeledSelect";
import { Modal } from "../../../components/Modal";
import { Notice } from "../../../components/Notice";
import { RecordField, RecordFieldGroup } from "../../../components/RecordDetailParts";
import { labelOptions } from "../../../utils/labelOptions";
import { COMPARISONS_HELP } from "./help";
import { scoreProblem, valueText } from "./matrixModel";
import { PartReferenceList, ReferencesField } from "./PartReferences";
import { chosenFrom } from "./partText";
import { MANDATORY_RESULT_LABEL } from "./partTypes";
import type { Cell, MandatoryResult, ScoreEntry } from "./partTypes";
import type { Criterion } from "./types";
import { useStoredField } from "./useStoredField";

const VALUE_WIDTH = "14rem";

/** Who recorded a value, and who confirmed it, in one sentence; null for a cell without a value. */
function originText(cell: Cell): string | null {
  if (!cell.recorded_at) return null;
  const by = cell.recorded_by_name ?? "a former user";
  const at = new Date(cell.recorded_at).toLocaleString();
  const confirmed = cell.confirmed_at
    ? ` Confirmed by ${cell.confirmed_by_name ?? "a former user"} on ${new Date(cell.confirmed_at).toLocaleString()}.` : "";
  if (cell.basis === "proposed") return `Proposed by an AI client of ${by} on ${at}.${confirmed}`;
  if (cell.basis === "answered") return `Answered by ${by} through an AI client on ${at}.`;
  return `Recorded by ${by} on ${at}.`;
}

/**
 * @param projectId / comparisonId The comparison.
 * @param option The option's id and name.
 * @param criterion The criterion.
 * @param cell What is stored.
 * @param unsaved The value typed in the matrix and not saved yet.
 * @param scale The lowest and highest score.
 * @param editable Whether the person may change it.
 * @param error The message of the last refused save.
 * @param onSave Receives what the person changed of the cell; the server keeps the rest.
 * @param onConfirm Confirms that a marked value still stands; left out where the person may not.
 * @param onClose Closes the dialog.
 */
export function CellDialog({ projectId, comparisonId, option, criterion, cell, unsaved, scale, editable, error, onSave, onConfirm, onClose }: {
  projectId: string;
  comparisonId: string;
  option: { id: string; label: string };
  criterion: Criterion;
  cell: Cell;
  unsaved?: string;
  scale: { min: number; max: number };
  editable: boolean;
  error?: string | null;
  onSave: (entry: ScoreEntry) => void;
  onConfirm?: () => void;
  onClose: () => void;
}) {
  const mandatory = criterion.kind === "mandatory";
  const stored = valueText(mandatory ? cell.result : cell.score);
  const [value, setValue] = useStoredField(stored, unsaved);
  const [rationale, setRationale, rationaleChanged] = useStoredField(cell.rationale ?? "");
  const [evidence, setEvidence, evidenceChanged] = useStoredField(chosenFrom(cell.evidence));
  const problem = mandatory ? null : scoreProblem(value, scale);
  const origin = originText(cell);
  // A proposed value is stored as the person's own by saving it unchanged.
  const valueGiven = value !== stored || cell.is_proposed;
  const shown = stored === "" ? "–" : mandatory ? MANDATORY_RESULT_LABEL[stored as MandatoryResult] : stored;

  const marks = (
    <>
      {cell.is_proposed && <Notice tone="warning" title="Proposed by AI">Nobody has confirmed this value. Save it to record it as your own.</Notice>}
      {cell.needs_reassessment_since && (
        <Notice
          tone="warning" title="Needs reassessment"
          action={onConfirm && <button type="button" className="btn" onClick={onConfirm}>Confirm value</button>}
        >
          A record this value rests on changed on {new Date(cell.needs_reassessment_since).toLocaleDateString()}.
        </Notice>
      )}
      {cell.is_provisional && <Notice>No score is agreed yet. This is the mean, or the common result, of the evaluators.</Notice>}
    </>
  );

  if (!editable) {
    return (
      <Modal title={`${option.label}: ${criterion.label}`} onClose={onClose} size="lg">
        <div className="stack">
          {marks}
          <RecordField label={mandatory ? "Result" : "Score"} value={shown} />
          {cell.rationale ? <RecordField markdown label="Rationale" value={cell.rationale} /> : <p className="text-muted">No rationale recorded.</p>}
          {(cell.evidence.length > 0 || cell.hidden_evidence > 0) && (
            <RecordFieldGroup label="Evidence" help={COMPARISONS_HELP.evidence}>
              <PartReferenceList references={cell.evidence} hidden={cell.hidden_evidence} projectId={projectId} />
            </RecordFieldGroup>
          )}
          {origin && <span className="text-muted">{origin}</span>}
        </div>
      </Modal>
    );
  }

  return (
    <Modal title={`${option.label}: ${criterion.label}`} onClose={onClose} size="lg">
      <div className="stack">
        {marks}
        {mandatory ? (
          <LabeledSelect
            fixedWidth={VALUE_WIDTH} help={COMPARISONS_HELP.mandatoryResult} label="Result" placeholder="–" value={value} onChange={setValue}
            options={labelOptions(MANDATORY_RESULT_LABEL)}
          />
        ) : (
          <div style={{ maxWidth: VALUE_WIDTH }}>
            <TextField
              help={COMPARISONS_HELP.score} label={`Score (from ${scale.min} to ${scale.max})`} value={value} onChange={setValue}
              inputProps={{ type: "number", min: scale.min, max: scale.max, step: "any" }} hint={problem ?? undefined}
            />
          </div>
        )}
        {(criterion.lowest_meaning || criterion.highest_meaning) && (
          <span className="text-muted" style={{ overflowWrap: "anywhere" }}>
            {[criterion.lowest_meaning && `${scale.min}: ${criterion.lowest_meaning}`, criterion.highest_meaning && `${scale.max}: ${criterion.highest_meaning}`]
              .filter(Boolean).join(" · ")}
          </span>
        )}
        <TextAreaField markdown="math" help={COMPARISONS_HELP.rationale} label="Rationale" value={rationale} onChange={setRationale} />
        <ReferencesField
          label="Evidence" help={COMPARISONS_HELP.evidence} projectId={projectId} comparisonId={comparisonId} records={evidence}
          hidden={cell.hidden_evidence} onChange={setEvidence}
        />
        {origin && <span className="text-muted">{origin}</span>}
        <FormActions
          error={error} onCancel={onClose} saveDisabled={problem !== null || !(valueGiven || rationaleChanged || evidenceChanged)}
          onSave={() => onSave({
            option_id: option.id, criterion_id: criterion.id,
            ...(rationaleChanged && { rationale: rationale || null }),
            ...(evidenceChanged && { evidence: evidence.map(({ type, id }) => ({ type, id })) }),
            ...(valueGiven && (mandatory ? { result: value === "" ? null : value as MandatoryResult } : { score: value === "" ? null : value })),
          })}
        />
      </div>
    </Modal>
  );
}
