/**
 * Module: modules/decisions/comparisons/CriterionDialog
 *
 * One evaluation criterion of a comparison: what it is, its kind, how options are scored under it, what the ends of the scale mean
 * and the records it comes from.
 *
 * Responsibilities: create a criterion, on its own or from records; edit one; or show one to a reader who may not edit.
 *
 * Design decisions:
 * - The weight is not here: a weight means something only beside the others, so all of them are set together on the Weights tab.
 * - Several records make one criterion, whose name is the first one's until the person gives it another.
 *
 * External dependencies: `Modal`, `PartReferences`.
 */
import { FormActions } from "../../../components/FormActions";
import { TextAreaField, TextField } from "../../../components/FormFields";
import { FormGrid, FormGridFull } from "../../../components/FormGrid";
import { LabeledSelect } from "../../../components/LabeledSelect";
import { MarkdownView } from "../../../components/MarkdownView";
import { Modal } from "../../../components/Modal";
import { RecordField, RecordFieldGroup } from "../../../components/RecordDetailParts";
import { labelOptions } from "../../../utils/labelOptions";
import { COMPARISONS_HELP } from "./help";
import { PartReferenceList, ReferencesField } from "./PartReferences";
import { chosenFrom } from "./partText";
import type { CriterionValues } from "./partTypes";
import { amount, CRITERION_KIND_LABEL, SCORE_METHOD_LABEL } from "./types";
import type { Criterion, CriterionKind, ScoreMethod } from "./types";
import { useShownNames } from "./useShownNames";
import { useStoredField } from "./useStoredField";

const SELECT_WIDTH = "14rem";

/**
 * @param projectId / comparisonId The comparison.
 * @param criterion The criterion shown or edited; null for a new one.
 * @param editable Whether the person may change it.
 * @param error The message of the last refused save.
 * @param onSave Receives the values.
 * @param onClose Closes the dialog.
 */
export function CriterionDialog({ projectId, comparisonId, criterion, editable, error, onSave, onClose }: {
  projectId: string;
  comparisonId: string;
  criterion: Criterion | null;
  editable: boolean;
  error?: string | null;
  onSave: (values: CriterionValues) => void;
  onClose: () => void;
}) {
  const names = useShownNames();
  const [label, setLabel] = useStoredField(criterion?.label ?? "");
  const [kind, setKind] = useStoredField<CriterionKind>(criterion?.kind ?? "weighted");
  const [method, setMethod] = useStoredField<ScoreMethod>(criterion?.score_method ?? "scale");
  const [description, setDescription] = useStoredField(criterion?.description ?? "");
  const [lowest, setLowest] = useStoredField(criterion?.lowest_meaning ?? "");
  const [highest, setHighest] = useStoredField(criterion?.highest_meaning ?? "");
  const [importance, setImportance] = useStoredField(criterion?.importance_rationale ?? "");
  const [sources, setSources] = useStoredField(chosenFrom(criterion?.sources ?? []));
  const weighted = kind === "weighted";

  if (!editable && criterion) {
    return (
      <Modal title={criterion.label} onClose={onClose} size="lg">
        <div className="stack">
          {criterion.description && <MarkdownView math text={criterion.description} />}
          <div className="row" style={{ gap: "2rem", flexWrap: "wrap" }}>
            <RecordField label="Kind" value={CRITERION_KIND_LABEL[criterion.kind]} />
            {criterion.kind === "weighted" && <RecordField label="How options are scored" value={SCORE_METHOD_LABEL[criterion.score_method]} />}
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
              required={criterion !== null || sources.length === 0} help={COMPARISONS_HELP.criterionName} label="Name" value={label}
              onChange={setLabel} inputProps={{ maxLength: 500 }}
            />
          </FormGridFull>
          <LabeledSelect
            fixedWidth={SELECT_WIDTH} placeholder={null} help={COMPARISONS_HELP.criterionKind} label="Kind" value={kind}
            onChange={(next) => setKind(next as CriterionKind)} options={labelOptions(CRITERION_KIND_LABEL)}
          />
          {weighted && (
            <LabeledSelect
              fixedWidth={SELECT_WIDTH} placeholder={null} help={COMPARISONS_HELP.scoreMethod} label="How options are scored" value={method}
              onChange={(next) => setMethod(next as ScoreMethod)} options={labelOptions(SCORE_METHOD_LABEL)}
            />
          )}
          <FormGridFull>
            <ReferencesField
              label="Source records" help={COMPARISONS_HELP.sources} projectId={projectId} comparisonId={comparisonId} records={sources}
              hidden={criterion?.hidden_sources} onChange={setSources}
            />
          </FormGridFull>
          <FormGridFull>
            <TextAreaField markdown="math" help={COMPARISONS_HELP.criterionDescription} label="Description" value={description} onChange={setDescription} />
          </FormGridFull>
          {weighted && method === "scale" && (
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
          error={error} onCancel={onClose} saveDisabled={label.trim() === "" && (criterion !== null || sources.length === 0)}
          onSave={() => onSave({
            label: names.store(label.trim()) || null, kind, description: description || null, score_method: weighted ? method : "scale",
            lowest_meaning: lowest || null, highest_meaning: highest || null, importance_rationale: importance || null,
            sources: sources.map(({ type, id }) => ({ type, id })),
          })}
        />
      </div>
    </Modal>
  );
}
