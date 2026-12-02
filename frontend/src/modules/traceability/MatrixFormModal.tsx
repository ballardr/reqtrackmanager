/**
 * Module: modules/traceability/MatrixFormModal
 *
 * The dialog that defines a traceability matrix: the records of the first column and up to the server's number of further
 * columns, each reached from the one before by links. It saves a matrix (project or profile) or, with `adHoc`, hands the
 * definition back to be generated without saving.
 *
 * Responsibilities: hold the definition, offer the same link choices a rule offers (`LinkChoiceFields`) and the same
 * scope conditions (`RuleTreeEditor`), and keep the dialog open with the server's reason when it is refused.
 *
 * Dependencies: `LinkChoiceFields`, `RuleTreeEditor`, `ruleTree`.
 */
import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { FieldCaption } from "../../components/FieldHelp";
import { FormActions } from "../../components/FormActions";
import { TextAreaField, TextField } from "../../components/FormFields";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Modal } from "../../components/Modal";
import { toErrorMessage } from "../../context/ToastContext";
import { labelOptions } from "../../utils/labelOptions";
import { MATRIX_HELP } from "./help";
import { LinkProjectsField, LinkTypesField, TargetsField } from "./LinkChoiceFields";
import { collapseRoot, offeredTypes, openRoot, treeProblem } from "./ruleTree";
import { RuleTreeEditor } from "./RuleTreeEditor";
import {
  LINK_DIRECTION_LABEL,
  type LinkDirection,
  type MatrixDefinition,
  type MatrixLevel,
  type MatrixOptions,
  type MatrixValues,
  type RuleNode,
} from "./ruleTypes";

const newLevel = (): MatrixLevel => ({ targets: [], link_types: { mode: "any" }, direction: "either", label: "" });

/** What stops the definition being generated or saved, or `null`. */
function definitionProblem(rowType: string, scope: RuleNode | null, levels: MatrixLevel[]): string | null {
  if (!rowType) return "Choose the record type of the first column.";
  const scopeProblem = scope ? treeProblem(scope) : null;
  if (scopeProblem) return scopeProblem;
  if (levels.some((level) => level.targets.length === 0)) return "Choose a record type for each column.";
  if (levels.some((level) => level.link_types.mode === "types" && (level.link_types.ids ?? []).length === 0)) return "Choose at least one link type.";
  return null;
}

/**
 * @param options What a matrix may name.
 * @param initial The values to start from: the matrix being edited, a copy, a template's, or the ad hoc one on screen.
 * @param editing `initial` is a saved matrix being changed, not the start of a new one.
 * @param adHoc Generate without saving: no name is asked for.
 * @param title The dialog title.
 * @param onSave Saves the matrix; a rejection keeps the dialog open. With `adHoc`, only `definition` is meaningful.
 * @param onClose Closes the dialog.
 */
export function MatrixFormModal({
  options, initial, editing = false, adHoc = false, title, onSave, onClose,
}: {
  options: MatrixOptions;
  initial?: Partial<MatrixValues>;
  editing?: boolean;
  adHoc?: boolean;
  title: string;
  onSave: (values: MatrixValues) => Promise<void>;
  onClose: () => void;
}) {
  const definition: MatrixDefinition | undefined = initial?.definition;
  const [name, setName] = useState(initial?.name ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [rowType, setRowType] = useState(definition?.rows.artefact_type ?? "");
  const [rowSubtype, setRowSubtype] = useState(definition?.rows.subtype ?? "");
  const [scope, setScope] = useState<RuleNode>(() => openRoot(definition?.rows.applies_when));
  const [levels, setLevels] = useState<MatrixLevel[]>(() => definition?.levels ?? [newLevel()]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const source = options.types.find((t) => t.artefact_type === rowType);
  const wanted = collapseRoot(scope);
  const problem = definitionProblem(rowType, wanted, levels);
  const ready = !problem && !busy && (adHoc || name.trim() !== "");
  const setLevel = (index: number, next: MatrixLevel) => setLevels((all) => all.map((l, i) => (i === index ? next : l)));

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await onSave({
        name: name.trim(), description: description.trim(),
        definition: { rows: { artefact_type: rowType, subtype: rowSubtype || null, applies_when: wanted }, levels },
      });
      onClose();
    } catch (err) {
      setError(toErrorMessage(err, "The matrix could not be saved."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={title} onClose={onClose} size="lg">
      <div className="stack">
        <FormGrid minColumn="14rem">
          {!adHoc && (
            <>
              <FormGridFull>
                <TextField required helpNotNeeded label="Name" value={name} onChange={setName} inputProps={{ maxLength: 200 }} />
              </FormGridFull>
              <FormGridFull>
                <TextAreaField
                  helpNotNeeded plainText="Configuration text shown in lists" label="Description" value={description}
                  onChange={setDescription} inputProps={{ maxLength: 500 }}
                />
              </FormGridFull>
            </>
          )}
          <LabeledSelect
            required label="First column" help={MATRIX_HELP.rowType} value={rowType}
            options={offeredTypes(options, [definition?.rows.artefact_type]).filter((t) => t.can_be_source).map((t) => ({ value: t.artefact_type, label: t.label }))}
            onChange={(value) => { setRowType(value); setRowSubtype(""); }}
          />
          {source && source.subtypes.length > 0 && (
            <LabeledSelect
              label="Sub-type" help={MATRIX_HELP.rowSubtype} value={rowSubtype} placeholder="Any sub-type" onChange={setRowSubtype}
              options={source.subtypes.map((subtype) => ({ value: subtype, label: subtype }))}
            />
          )}
          <FormGridFull>
            <div className="stack" style={{ gap: "var(--space-1)" }}>
              <FieldCaption label="Only records where" help={MATRIX_HELP.rowCondition} />
              <RuleTreeEditor name="Only records where" kind="scope" value={scope} onChange={setScope} options={options} sourceType={rowType} />
            </div>
          </FormGridFull>
          {levels.map((level, index) => {
            const column = `Column ${index + 2}`;
            return (
              <FormGridFull key={index}>
                <fieldset
                  className="stack"
                  style={{ border: "1px solid var(--color-border)", borderRadius: "var(--radius)", padding: "var(--space-3)", margin: 0, minWidth: 0 }}
                >
                  <legend style={{ fontWeight: 600 }}>{column}</legend>
                  <FormGrid minColumn="12rem">
                    <TargetsField
                      name={`${column}: record types`} options={options} value={level.targets}
                      onChange={(targets) => setLevel(index, { ...level, targets })}
                    />
                    <LabeledSelect
                      label="Direction" ariaLabel={`${column}: direction`} help={MATRIX_HELP.columnDirection} value={level.direction}
                      placeholder={null} options={labelOptions(LINK_DIRECTION_LABEL)}
                      onChange={(direction) => setLevel(index, { ...level, direction: direction as LinkDirection })}
                    />
                    <LinkTypesField
                      name={column} options={options} value={level.link_types}
                      onChange={(link_types) => setLevel(index, { ...level, link_types })}
                    />
                    <LinkProjectsField
                      name={column} value={level.projects ?? []}
                      onChange={(projects) => setLevel(index, { ...level, projects })}
                    />
                    <TextField
                      label="Heading" ariaLabel={`${column}: heading`} help={MATRIX_HELP.columnLabel} value={level.label}
                      inputProps={{ maxLength: 120 }} onChange={(label) => setLevel(index, { ...level, label })}
                    />
                  </FormGrid>
                  {levels.length > 1 && (
                    <button
                      type="button" className="btn btn-sm row" style={{ alignSelf: "flex-start" }} aria-label={`Remove ${column}`}
                      onClick={() => setLevels((all) => all.filter((_, i) => i !== index))}
                    >
                      <Trash2 size={14} aria-hidden="true" /> Remove column
                    </button>
                  )}
                </fieldset>
              </FormGridFull>
            );
          })}
          <FormGridFull>
            <button
              type="button" className="btn row" disabled={levels.length >= options.max_levels}
              onClick={() => setLevels((all) => [...all, newLevel()])}
            >
              <Plus size={16} aria-hidden="true" /> Add column
            </button>
          </FormGridFull>
          {problem && (
            <FormGridFull>
              <p className="text-muted" style={{ margin: 0 }}>{problem}</p>
            </FormGridFull>
          )}
        </FormGrid>
        <FormActions
          error={error} onCancel={onClose} onSave={() => void save()} saveDisabled={!ready} cancelDisabled={busy}
          saveLabel={adHoc ? "Generate" : editing ? "Save" : "Create"}
        />
      </div>
    </Modal>
  );
}
