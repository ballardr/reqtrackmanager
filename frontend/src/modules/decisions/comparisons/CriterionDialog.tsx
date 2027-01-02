/**
 * Module: modules/decisions/comparisons/CriterionDialog
 *
 * One evaluation criterion of a comparison: what it is, its type with the settings that go with it, what the ends of the scale mean
 * and the records it comes from.
 *
 * Responsibilities: create a criterion, on its own or from records; edit one; or show one to a reader who may not edit.
 *
 * Design decisions:
 * - The weight is not here: a weight means something only beside the others, so all of them are set together on the Weights tab.
 * - A new criterion made from records leaves its type to the server until the person chooses one, because an approved requirement or
 *   decision makes it a mandatory Pass or Fail.
 * - What the comparison type enforces stays visible and unavailable, with the reason under each field.
 * - Several records make one criterion, whose name is the first one's until the person gives it another.
 *
 * External dependencies: `Modal`, `PartReferences`, `CriterionSettingsFields`.
 */
import { FormActions } from "../../../components/FormActions";
import { TextAreaField, TextField } from "../../../components/FormFields";
import { FormGrid, FormGridFull } from "../../../components/FormGrid";
import { MarkdownView } from "../../../components/MarkdownView";
import { Modal } from "../../../components/Modal";
import { RecordField, RecordFieldGroup } from "../../../components/RecordDetailParts";
import { CriterionSettingsFields } from "./CriterionSettingsFields";
import { givesScore, mandatoryText, numberScoringText, scaleOf, settingsOf, settingsProblem, usedSettings, usualSettings } from "./criterionSettings";
import type { CriterionForm } from "./criterionSettings";
import { enforcedReason, withLock, type FieldLock } from "./enforcedText";
import { COMPARISONS_HELP } from "./help";
import { PartReferenceList, ReferencesField } from "./PartReferences";
import { chosenFrom } from "./partText";
import type { CriterionValues } from "./partTypes";
import { amount, CRITERION_TYPE_LABEL, SCORE_METHOD_LABEL } from "./types";
import type { Criterion } from "./types";
import { useShownNames } from "./useShownNames";
import { useStoredField } from "./useStoredField";

/**
 * @param projectId / comparisonId The comparison.
 * @param criterion The criterion shown or edited; null for a new one.
 * @param scale The comparison's lowest and highest score.
 * @param isIndependent Whether evaluators score separately.
 * @param editable Whether the person may change it.
 * @param error The message of the last refused save.
 * @param onSave Receives the values.
 * @param onClose Closes the dialog.
 */
export function CriterionDialog({ projectId, comparisonId, criterion, scale, isIndependent, editable, error, onSave, onClose }: {
  projectId: string;
  comparisonId: string;
  criterion: Criterion | null;
  scale: { min: number; max: number };
  isIndependent: boolean;
  editable: boolean;
  error?: string | null;
  onSave: (values: CriterionValues) => void;
  onClose: () => void;
}) {
  const names = useShownNames();
  const [label, setLabel] = useStoredField(criterion?.label ?? "");
  // `own` is null while the person has not chosen a type for a criterion made from records.
  const [own, setSettings] = useStoredField<CriterionForm | null>(criterion && settingsOf(criterion));
  const [description, setDescription] = useStoredField(criterion?.description ?? "");
  const [lowest, setLowest] = useStoredField(criterion?.lowest_meaning ?? "");
  const [highest, setHighest] = useStoredField(criterion?.highest_meaning ?? "");
  const [importance, setImportance] = useStoredField(criterion?.importance_rationale ?? "");
  const [sources, setSources] = useStoredField(chosenFrom(criterion?.sources ?? []));
  const typeName = criterion?.enforced_by_type;
  const lock: FieldLock | undefined = typeName ? { hint: `Enforced by ${typeName}`, reason: enforcedReason(typeName) } : undefined;
  const settings = own ?? (sources.length > 0 ? null : settingsOf(usualSettings("scale")));

  if (!editable && criterion) {
    const own = scaleOf(criterion, scale);
    const counts = criterion.criterion_type === "pass_fail" && criterion.is_weighted;
    return (
      <Modal title={criterion.label} onClose={onClose} size="lg">
        <div className="stack">
          {criterion.description && <MarkdownView math text={criterion.description} />}
          <div className="row" style={{ gap: "2rem", flexWrap: "wrap" }}>
            <RecordField label="Type" value={CRITERION_TYPE_LABEL[criterion.criterion_type]} />
            <RecordField label="Mandatory" value={mandatoryText(criterion)} />
            {criterion.enforced_by_type && <RecordField label="Enforced by" value={criterion.enforced_by_type} />}
            {criterion.unit && <RecordField label="Unit" value={criterion.unit} />}
            {criterion.criterion_type === "scale" && <RecordField label="How options are scored" value={SCORE_METHOD_LABEL[criterion.score_method]} />}
            {givesScore(criterion) && <RecordField label="Scale" value={`${own.min} to ${own.max}`} />}
            {criterion.number_scoring && <RecordField label="How the number is scored" value={numberScoringText(criterion.number_scoring, criterion.unit)} />}
            {counts && <RecordField label="Score of a pass" value={amount(criterion.pass_score ?? own.max, 3)} />}
            {counts && <RecordField label="Score of a fail" value={amount(criterion.fail_score ?? own.min, 3)} />}
            {criterion.share !== null && <RecordField label="Share of the weight" value={`${amount(criterion.share, 1)}%`} />}
            {criterion.lowest_meaning && <RecordField label="Meaning of the lowest score" value={criterion.lowest_meaning} />}
            {criterion.highest_meaning && <RecordField label="Meaning of the highest score" value={criterion.highest_meaning} />}
          </div>
          {criterion.importance_rationale && <RecordField markdown label="Reason for the importance" value={criterion.importance_rationale} />}
          {(criterion.sources.length > 0 || criterion.hidden_sources > 0) && (
            <RecordFieldGroup label="Source records" help={COMPARISONS_HELP.sources}>
              <PartReferenceList references={criterion.sources} hidden={criterion.hidden_sources} projectId={projectId} />
            </RecordFieldGroup>
          )}
        </div>
      </Modal>
    );
  }

  return (
    <Modal title={criterion ? `Edit ${criterion.label}` : "New evaluation criterion"} onClose={onClose} size="lg">
      <div className="stack">
        <FormGrid minColumn="14rem">
          <FormGridFull>
            <TextField
              required={criterion !== null || sources.length === 0} help={withLock(COMPARISONS_HELP.criterionName, lock)} label="Name" value={label}
              onChange={setLabel} disabled={lock !== undefined} hint={lock?.hint} inputProps={{ maxLength: 500 }}
            />
          </FormGridFull>
          <CriterionSettingsFields
            value={settings} onChange={setSettings} scale={scale} isIndependent={isIndependent} isNew={criterion === null} lock={lock}
            fromSource={criterion === null && sources.length > 0 ? "From the source records" : undefined}
          />
          <FormGridFull>
            <ReferencesField
              label="Source records" help={COMPARISONS_HELP.sources} projectId={projectId} comparisonId={comparisonId} records={sources}
              hidden={criterion?.hidden_sources} onChange={setSources}
            />
          </FormGridFull>
          <FormGridFull>
            <TextAreaField markdown="math" help={COMPARISONS_HELP.criterionDescription} label="Description" value={description} onChange={setDescription} />
          </FormGridFull>
          {settings?.criterion_type === "scale" && settings.score_method === "scale" && (
            <>
              <TextField
                help={COMPARISONS_HELP.lowestMeaning} label="Meaning of the lowest score" value={lowest} onChange={setLowest}
                inputProps={{ maxLength: 500 }}
              />
              <TextField
                help={COMPARISONS_HELP.highestMeaning} label="Meaning of the highest score" value={highest} onChange={setHighest}
                inputProps={{ maxLength: 500 }}
              />
            </>
          )}
          <FormGridFull>
            <TextAreaField
              markdown="math" help={COMPARISONS_HELP.importanceReason} label="Reason for the importance" value={importance} onChange={setImportance}
            />
          </FormGridFull>
        </FormGrid>
        <FormActions
          error={error} onCancel={onClose}
          saveDisabled={(label.trim() === "" && (criterion !== null || sources.length === 0)) || (settings !== null && settingsProblem(settings, scale) !== null)}
          onSave={() => onSave({
            label: names.store(label.trim()) || null, description: description || null, ...(settings && usedSettings(settings)),
            lowest_meaning: lowest || null, highest_meaning: highest || null, importance_rationale: importance || null,
            sources: sources.map(({ type, id }) => ({ type, id })),
          })}
        />
      </div>
    </Modal>
  );
}
