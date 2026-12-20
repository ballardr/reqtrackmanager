/**
 * Module: modules/traceability/ConfigurationSettingsFields
 *
 * The field group that edits configuration requirements: the modules (or parts of modules) a project must have on and the
 * configuration checks it must pass, each with a level. A profile's tab and a project's section both edit through it, so a
 * change reaches both.
 *
 * Responsibilities:
 * - Hold no state besides the open dialog: the caller owns the rows and receives each change.
 * - Add or edit one requirement in a dialog and remove one from the list; a module or check the offered options no longer
 *   contain still shows under its key and can be removed.
 *
 * Design decisions: a requirement is identified by its kind, key and part, which a policy holds at most once, so saving one
 * for a choice that exists replaces it. The add control opens on request; no empty pickers sit under the list.
 *
 * Dependencies: `LabeledSelect`, `ItemRowList`, `ActionMenu`, `GOVERNANCE_HELP`.
 */
import { useState } from "react";

import { ActionMenu } from "../../components/ActionMenu";
import { FormActions } from "../../components/FormActions";
import { HeadedSection } from "../../components/HeadedSection";
import { ItemRowList } from "../../components/ItemRowList";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Modal } from "../../components/Modal";
import { labelOptions } from "../../utils/labelOptions";
import { GOVERNANCE_HELP } from "./help";
import { configurationKey, requirementName } from "./policyText";
import {
  CONFIGURATION_LEVEL_LABEL, type ConfigurationCheck, type ConfigurationLevel, type ConfigurationModule,
  type ConfigurationRequirement,
} from "./types";

const KIND_LABEL = { module: "Module", check: "Check" } as const;

/**
 * @param rows The requirements being edited.
 * @param onChange Called with the new rows after any change.
 * @param modules The modules a row may name.
 * @param checks The checks a row may name.
 * @param nested Whether the group sits inside another headed group, so its heading is one level lower.
 */
export function ConfigurationSettingsFields({
  rows, onChange, modules, checks, nested = false,
}: {
  rows: ConfigurationRequirement[];
  onChange: (rows: ConfigurationRequirement[]) => void;
  modules: ConfigurationModule[];
  checks: ConfigurationCheck[];
  nested?: boolean;
}) {
  const [editing, setEditing] = useState<ConfigurationRequirement | "new" | null>(null);

  function save(next: ConfigurationRequirement, previous: ConfigurationRequirement | null) {
    const others = rows.filter((r) => configurationKey(r) !== configurationKey(next) && (previous === null || configurationKey(r) !== configurationKey(previous)));
    onChange([...others, next]);
    setEditing(null);
  }

  return (
    <HeadedSection
      title="Configuration requirements" help={GOVERNANCE_HELP.configurationRequirements} level={nested ? 4 : 3}
      actions={<button type="button" className="btn" onClick={() => setEditing("new")}>Add requirement</button>}
    >
      {rows.length === 0 && <p className="text-muted">No requirement is set.</p>}
      <ItemRowList
        label="Configuration requirements" emptyName="Requirement"
        items={rows.map((row) => {
          const name = requirementName(row, modules, checks);
          return {
            id: configurationKey(row),
            name: `${KIND_LABEL[row.kind]} · ${name}`,
            detail: CONFIGURATION_LEVEL_LABEL[row.level],
            actions: (
              <ActionMenu
                triggerLabel={`Actions for ${name}`}
                items={[
                  { label: "Edit requirement", onSelect: () => setEditing(row) },
                  { label: "Remove", danger: true, onSelect: () => onChange(rows.filter((r) => configurationKey(r) !== configurationKey(row))) },
                ]}
              />
            ),
          };
        })}
      />
      {editing !== null && (
        <ConfigurationRequirementModal
          initial={editing === "new" ? null : editing} modules={modules} checks={checks}
          onClose={() => setEditing(null)} onSave={(next) => save(next, editing === "new" ? null : editing)}
        />
      )}
    </HeadedSection>
  );
}

/**
 * The dialog that adds or edits one requirement.
 *
 * @param initial The requirement being edited, `null` for a new one.
 * @param modules The modules a requirement may name.
 * @param checks The checks a requirement may name.
 * @param onSave Called with the requirement.
 * @param onClose Closes the dialog.
 */
function ConfigurationRequirementModal({
  initial, modules, checks, onSave, onClose,
}: {
  initial: ConfigurationRequirement | null;
  modules: ConfigurationModule[];
  checks: ConfigurationCheck[];
  onSave: (row: ConfigurationRequirement) => void;
  onClose: () => void;
}) {
  const [kind, setKind] = useState<"module" | "check">(initial?.kind ?? "module");
  const [moduleKey, setModuleKey] = useState(initial?.kind === "module" ? initial.key : "");
  const [part, setPart] = useState(initial?.sub_component ?? "");
  const [checkKey, setCheckKey] = useState(initial?.kind === "check" ? initial.key : "");
  const [level, setLevel] = useState<ConfigurationLevel>(initial?.level ?? "required");
  const chosen = kind === "module" ? moduleKey : checkKey;
  const parts = modules.find((m) => m.key === moduleKey)?.parts ?? [];

  return (
    <Modal title={initial ? "Edit requirement" : "Add requirement"} onClose={onClose}>
      <div className="stack">
        <FormActions
          onCancel={onClose} saveLabel={initial ? "Save" : "Add"} saveDisabled={chosen === ""}
          onSave={() => onSave({ kind, key: chosen, sub_component: kind === "module" && part ? part : null, level })}
        />
        <LabeledSelect
          label="Requires" help={GOVERNANCE_HELP.configurationKind} value={kind} placeholder={null} required
          onChange={(next) => setKind(next === "check" ? "check" : "module")}
          options={[{ value: "module", label: KIND_LABEL.module }, { value: "check", label: KIND_LABEL.check }]}
        />
        {kind === "module" ? (
          <>
            <LabeledSelect
              label="Module" help={GOVERNANCE_HELP.configurationModule} value={moduleKey} required
              onChange={(next) => { setModuleKey(next); setPart(""); }}
              options={modules.map((m) => ({ value: m.key, label: m.name }))}
            />
            <LabeledSelect
              label="Part" help={GOVERNANCE_HELP.configurationPart} value={part} onChange={setPart}
              placeholder="The whole module" options={parts.map((p) => ({ value: p.key, label: p.name }))} disabled={parts.length === 0}
            />
          </>
        ) : (
          <LabeledSelect
            label="Check" value={checkKey} onChange={setCheckKey} required
            help={[GOVERNANCE_HELP.configurationCheck, ...checks.map((c) => `${c.name}: ${c.description}`)].join("\n")}
            options={checks.map((c) => ({ value: c.key, label: c.name }))}
          />
        )}
        <LabeledSelect
          label="Level" help={GOVERNANCE_HELP.configurationLevel} value={level} placeholder={null}
          onChange={(next) => setLevel(next as ConfigurationLevel)} options={labelOptions(CONFIGURATION_LEVEL_LABEL)}
        />
      </div>
    </Modal>
  );
}
