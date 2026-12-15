/**
 * Module: modules/traceability/BaselineSettingsFields
 *
 * The field group that edits a baseline policy: which baselines and approvals the checks run before, whether project managers are
 * told of a refusal, which checks are enabled and, while the Required fields check is enabled, which fields a record
 * must have filled. A profile's tab and a project's section both edit through it, so a change reaches both.
 *
 * Responsibilities:
 * - Hold no state besides the open dialog: the caller owns the settings and receives each change.
 * - Add a required field through a dialog (a record type, optionally the kind of record it is limited to, then one of its
 *   fields) and remove one from the list; a field or kind the offered options no longer contain still shows under its
 *   key and can be removed.
 * - Show why the settings cannot be saved (no baseline kind, approval or record move chosen).
 *
 * Design decisions: no empty pickers sit under the list; the add control opens on request. `fieldsSlot` lets a profile
 * place the control that chooses the project whose fields are offered.
 *
 * Dependencies: `FormFields`, `LabeledSelect`, `ItemRowList`, `ActionMenu`, `GOVERNANCE_HELP`, `labelOptions`.
 */
import { useState, type ReactNode } from "react";

import { ActionMenu } from "../../components/ActionMenu";
import { FieldCaption } from "../../components/FieldHelp";
import { FormActions } from "../../components/FormActions";
import { CheckboxField } from "../../components/FormFields";
import { HeadedSection } from "../../components/HeadedSection";
import { InlineMessage } from "../../components/InlineMessage";
import { ItemRowList } from "../../components/ItemRowList";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Modal } from "../../components/Modal";
import { labelOptions } from "../../utils/labelOptions";
import { GOVERNANCE_HELP } from "./help";
import { baselineProblem, usesRequiredFields } from "./policyText";
import {
  APPROVAL_CHECK_LABEL, type ApprovalCheckMode, type BaselineCheckOption, type BaselineFieldOption, type BaselineSettings,
  type BaselineType, type RequiredField,
} from "./types";

/**
 * @param settings The baseline policy being edited.
 * @param onChange Called with the new policy after any change.
 * @param checkOptions The checks that can be enabled.
 * @param types The record types a baseline can hold.
 * @param fieldOptions The fields each record type offers, keyed by record type.
 * @param subtypeOptions The kinds of record each record type offers, keyed by record type; a type with none is absent.
 * @param fieldsSlot A control shown above the required-field list (a profile's project choice).
 * @param nested Whether the fields sit inside another headed group, so their headings are one level lower.
 */
export function BaselineSettingsFields({
  settings, onChange, checkOptions, types, fieldOptions, subtypeOptions, fieldsSlot, nested = false,
}: {
  settings: BaselineSettings;
  onChange: (settings: BaselineSettings) => void;
  checkOptions: BaselineCheckOption[];
  types: BaselineType[];
  fieldOptions: Record<string, BaselineFieldOption[]>;
  subtypeOptions: Record<string, string[]>;
  fieldsSlot?: ReactNode;
  nested?: boolean;
}) {
  const level = nested ? 4 : 3;
  const [adding, setAdding] = useState(false);
  const typeLabel = (type: string) => types.find((t) => t.artefact_type === type)?.label ?? type;
  const fieldLabel = (type: string, key: string) => fieldOptions[type]?.find((o) => o.key === key)?.label ?? key;
  const requirement = (field: RequiredField) =>
    `${typeLabel(field.artefact_type)}${field.subtype ? ` (${field.subtype})` : ""} · ${fieldLabel(field.artefact_type, field.field_key)}`;
  const inspects = (option: BaselineCheckOption) =>
    option.artefact_types.length === 0 ? "Inspects every record type." : `Inspects: ${option.artefact_types.map(typeLabel).join(", ")}.`;
  const problem = baselineProblem(settings);

  function toggleCheck(key: string, on: boolean) {
    const without = settings.checks.filter((k) => k !== key);
    onChange({ ...settings, checks: on ? [...without, key] : without });
  }

  function removeField(field: RequiredField) {
    onChange({
      ...settings,
      required_fields: settings.required_fields.filter((f) => requirement(f) !== requirement(field)),
    });
  }

  return (
    <div className="stack">
      <HeadedSection title="When the checks run" level={level}>
        <div className="stack" style={{ gap: "var(--space-1)" }}>
          <FieldCaption label="Baselines the checks run before" help={GOVERNANCE_HELP.baselineKinds} />
          <div className="row">
            <CheckboxField
              helpNotNeeded label="Stage baseline" checked={settings.applies_to_stage}
              onChange={(on) => onChange({ ...settings, applies_to_stage: on })}
            />
            <CheckboxField
              helpNotNeeded label="Manual baseline" checked={settings.applies_to_manual}
              onChange={(on) => onChange({ ...settings, applies_to_manual: on })}
            />
          </div>
          <InlineMessage>{problem}</InlineMessage>
        </div>
        <LabeledSelect
          label="Check record approvals" help={GOVERNANCE_HELP.baselineApprovals} placeholder={null} autoWidth
          value={settings.approval_checks} options={labelOptions(APPROVAL_CHECK_LABEL)}
          onChange={(value) => onChange({ ...settings, approval_checks: value as ApprovalCheckMode })}
        />
        <CheckboxField
          label="Check forward status changes" help={GOVERNANCE_HELP.baselineMoves} checked={settings.applies_to_moves}
          onChange={(on) => onChange({ ...settings, applies_to_moves: on })}
        />
        <CheckboxField
          label="Notify project managers" help={GOVERNANCE_HELP.baselineNotify} checked={settings.notify_managers}
          onChange={(on) => onChange({ ...settings, notify_managers: on })}
        />
      </HeadedSection>

      <HeadedSection title="Checks" help={GOVERNANCE_HELP.baselineChecks} level={level}>
        {checkOptions.length === 0 && <p className="text-muted">No baseline checks are available.</p>}
        {checkOptions.map((option) => (
          <CheckboxField
            key={option.key} label={option.name} help={inspects(option)} checked={settings.checks.includes(option.key)}
            onChange={(on) => toggleCheck(option.key, on)}
          />
        ))}
      </HeadedSection>

      {usesRequiredFields(settings.checks) && (
        <HeadedSection
          title="Required fields" help={GOVERNANCE_HELP.baselineRequiredFields} level={level}
          actions={<button type="button" className="btn" onClick={() => setAdding(true)}>Add required field</button>}
        >
          {fieldsSlot}
          {settings.required_fields.length === 0 && <p className="text-muted">No fields are required.</p>}
          <ItemRowList
            label="Required fields" emptyName="Field"
            items={settings.required_fields.map((field) => ({
              id: `${field.artefact_type}/${field.subtype ?? ""}/${field.field_key}`,
              name: requirement(field),
              actions: (
                <ActionMenu
                  triggerLabel={`Actions for ${requirement(field)}`}
                  items={[{ label: "Remove", danger: true, onSelect: () => removeField(field) }]}
                />
              ),
            }))}
          />
        </HeadedSection>
      )}
      {adding && (
        <AddRequiredFieldModal
          types={types} fieldOptions={fieldOptions} subtypeOptions={subtypeOptions} existing={settings.required_fields} onClose={() => setAdding(false)}
          onAdd={(field) => { onChange({ ...settings, required_fields: [...settings.required_fields, field] }); setAdding(false); }}
        />
      )}
    </div>
  );
}

/**
 * The dialog that adds one required field: a record type, optionally the kind of record it is limited to, then one of
 * the fields it offers that is not yet required for that choice.
 *
 * @param types The record types a baseline can hold.
 * @param fieldOptions The fields each record type offers.
 * @param subtypeOptions The kinds of record each record type offers.
 * @param existing The fields already required, which are not offered again.
 * @param onAdd Called with the chosen type and field.
 * @param onClose Closes the dialog.
 */
function AddRequiredFieldModal({
  types, fieldOptions, subtypeOptions, existing, onAdd, onClose,
}: {
  types: BaselineType[];
  fieldOptions: Record<string, BaselineFieldOption[]>;
  subtypeOptions: Record<string, string[]>;
  existing: RequiredField[];
  onAdd: (field: RequiredField) => void;
  onClose: () => void;
}) {
  const [type, setType] = useState("");
  const [subtype, setSubtype] = useState("");
  const [key, setKey] = useState("");
  const kinds = subtypeOptions[type] ?? [];
  const taken = new Set(existing.filter((f) => f.artefact_type === type && (f.subtype ?? "") === subtype).map((f) => f.field_key));
  const fields = (fieldOptions[type] ?? []).filter((o) => !taken.has(o.key));

  return (
    <Modal title="Add required field" onClose={onClose}>
      <div className="stack">
        <FormActions onCancel={onClose} saveLabel="Add" saveDisabled={!type || !key}
          onSave={() => onAdd({ artefact_type: type, field_key: key, subtype: subtype || null })}
        />
        <LabeledSelect
          required label="Record type" help={GOVERNANCE_HELP.baselineFieldType} value={type}
          onChange={(next) => { setType(next); setSubtype(""); setKey(""); }}
          options={types.map((t) => ({ value: t.artefact_type, label: t.label }))}
        />
        {kinds.length > 0 && (
          <LabeledSelect
            label="Limited to" help={GOVERNANCE_HELP.baselineFieldSubtype} value={subtype} placeholder="Every record of the type" autoWidth
            onChange={(next) => { setSubtype(next); setKey(""); }}
            options={kinds.map((kind) => ({ value: kind, label: kind }))}
          />
        )}
        <LabeledSelect
          required label="Field" help={GOVERNANCE_HELP.baselineFieldKey} value={key} onChange={setKey} disabled={!type}
          options={fields.map((o) => ({ value: o.key, label: o.label }))}
        />
      </div>
    </Modal>
  );
}
