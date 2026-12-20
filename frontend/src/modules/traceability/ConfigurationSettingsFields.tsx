/**
 * Module: modules/traceability/ConfigurationSettingsFields
 *
 * The field group that edits configuration requirements: the modules (or parts of modules) a project must have on, the
 * configuration checks it must pass and, for a profile, the values of project settings it must hold, each with a level and
 * (for a module or a setting) what is done beyond reporting a mismatch. A profile's tab and a project's section both edit
 * through it, so a change reaches both.
 *
 * Responsibilities:
 * - Hold no state besides the open dialog: the caller owns the rows and receives each change.
 * - Add or edit one requirement in a dialog and remove one from the list; a module or check the offered options no longer
 *   contain still shows under its key and can be removed.
 *
 * Design decisions: a requirement is identified by its kind, key and part, which a policy holds at most once, so saving one
 * for a choice that exists replaces it. The add control opens on request; no empty pickers sit under the list. A project
 * offers no settings and no lock, since a value a project could set and lift itself would lock nothing; a setting that can
 * only be checked offers only Report only.
 *
 * Dependencies: `LabeledSelect`, `ItemRowList`, `ActionMenu`, `ConfigurationValueFields`, `GOVERNANCE_HELP`.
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
import { ConfigurationValueFields } from "./ConfigurationValueFields";
import { configurationKey, requirementName, requirementValueText } from "./policyText";
import {
  CONFIGURATION_ENFORCEMENT_LABEL, CONFIGURATION_LEVEL_LABEL, type ConfigurationCheck, type ConfigurationEnforcement,
  type ConfigurationLevel, type ConfigurationModule, type ConfigurationRequirement, type ConfigurationSetting,
  type ConfigurationValue,
} from "./types";

const KIND_LABEL = { module: "Module", check: "Check", setting: "Setting" } as const;

/**
 * @param rows The requirements being edited.
 * @param onChange Called with the new rows after any change.
 * @param modules The modules a row may name.
 * @param checks The checks a row may name.
 * @param settings The settings a row may name.
 * @param extraActions Rows of the group's actions menu beside Add requirement (Apply now); none draws no menu.
 * @param ownedByProfile Whether the rows belong to a profile, which may require settings and lock; a project's own rows may not.
 * @param nested Whether the group sits inside another headed group, so its heading is one level lower.
 */
export function ConfigurationSettingsFields({
  rows, onChange, modules, checks, settings, ownedByProfile = false, extraActions = [], nested = false,
}: {
  rows: ConfigurationRequirement[];
  onChange: (rows: ConfigurationRequirement[]) => void;
  modules: ConfigurationModule[];
  checks: ConfigurationCheck[];
  settings: ConfigurationSetting[];
  ownedByProfile?: boolean;
  extraActions?: { label: string; onSelect: () => void }[];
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
      actions={(
        <>
          <button type="button" className="btn" onClick={() => setEditing("new")}>Add requirement</button>
          {extraActions.length > 0 && <ActionMenu triggerLabel="More configuration actions" items={extraActions} />}
        </>
      )}
    >
      {rows.length === 0 && <p className="text-muted">No requirement is set.</p>}
      <ItemRowList
        label="Configuration requirements" emptyName="Requirement"
        items={rows.map((row) => {
          const name = requirementName(row, modules, checks, settings);
          const value = requirementValueText(row, settings);
          return {
            id: configurationKey(row),
            name: `${KIND_LABEL[row.kind]} · ${name}`,
            detail: [
              CONFIGURATION_LEVEL_LABEL[row.level], row.enforcement === "check" ? null : CONFIGURATION_ENFORCEMENT_LABEL[row.enforcement], value || null,
            ].filter(Boolean).join(" · "),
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
          initial={editing === "new" ? null : editing} modules={modules} checks={checks} settings={settings}
          ownedByProfile={ownedByProfile} onClose={() => setEditing(null)} onSave={(next) => save(next, editing === "new" ? null : editing)}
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
  initial, modules, checks, settings, ownedByProfile, onSave, onClose,
}: {
  initial: ConfigurationRequirement | null;
  modules: ConfigurationModule[];
  checks: ConfigurationCheck[];
  settings: ConfigurationSetting[];
  ownedByProfile: boolean;
  onSave: (row: ConfigurationRequirement) => void;
  onClose: () => void;
}) {
  const offersSettings = ownedByProfile && settings.length > 0;
  const [kind, setKind] = useState<ConfigurationRequirement["kind"]>(initial?.kind ?? "module");
  const [moduleKey, setModuleKey] = useState(initial?.kind === "module" ? initial.key : "");
  const [part, setPart] = useState(initial?.sub_component ?? "");
  const [checkKey, setCheckKey] = useState(initial?.kind === "check" ? initial.key : "");
  const [settingKey, setSettingKey] = useState(initial?.kind === "setting" ? initial.key : "");
  const [value, setValue] = useState<ConfigurationValue | null>(initial?.kind === "setting" ? initial.value ?? null : null);
  const [level, setLevel] = useState<ConfigurationLevel>(initial?.level ?? "required");
  const [enforcement, setEnforcement] = useState<ConfigurationEnforcement>(initial?.enforcement ?? "check");
  const chosen = kind === "module" ? moduleKey : kind === "check" ? checkKey : settingKey;
  const parts = modules.find((m) => m.key === moduleKey)?.parts ?? [];
  const setting = settings.find((s) => s.key === settingKey);
  const checkOnly = kind === "check" || (kind === "setting" && setting?.check_only_reason != null);
  const effective: ConfigurationEnforcement = checkOnly ? "check" : enforcement;
  const filled = value !== null && (typeof value === "string" ? value !== "" : Array.isArray(value) ? value.length > 0 : Object.keys(value).length > 0);
  const kindOptions = [
    { value: "module", label: KIND_LABEL.module }, { value: "check", label: KIND_LABEL.check },
    ...(offersSettings ? [{ value: "setting", label: KIND_LABEL.setting }] : []),
  ];
  const enforcementOptions = (ownedByProfile ? ["check", "apply", "lock"] as const : ["check", "apply"] as const)
    .map((mode) => ({ value: mode, label: CONFIGURATION_ENFORCEMENT_LABEL[mode] }));

  function save() {
    onSave({
      kind, key: chosen, sub_component: kind === "module" && part ? part : null, level, enforcement: effective,
      ...(kind === "setting" ? { value } : {}),
    });
  }

  return (
    <Modal title={initial ? "Edit requirement" : "Add requirement"} onClose={onClose}>
      <div className="stack">
        <FormActions onCancel={onClose} saveLabel={initial ? "Save" : "Add"} saveDisabled={chosen === "" || (kind === "setting" && !filled)} onSave={save} />
        <LabeledSelect
          label="Requires" help={GOVERNANCE_HELP.configurationKind} value={kind} placeholder={null} required
          onChange={(next) => setKind(next === "check" ? "check" : next === "setting" ? "setting" : "module")} options={kindOptions}
        />
        {kind === "module" && (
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
        )}
        {kind === "check" && (
          <LabeledSelect
            label="Check" value={checkKey} onChange={setCheckKey} required
            help={[GOVERNANCE_HELP.configurationCheck, ...checks.map((c) => `${c.name}: ${c.description}`)].join("\n")}
            options={checks.map((c) => ({ value: c.key, label: c.name }))}
          />
        )}
        {kind === "setting" && (
          <>
            <LabeledSelect
              label="Setting" required value={settingKey} onChange={(next) => { setSettingKey(next); setValue(null); }}
              help={[GOVERNANCE_HELP.configurationSetting, ...settings.map((s) => `${s.name}: ${s.description}`)].join("\n")}
              options={settings.map((s) => ({ value: s.key, label: s.name }))}
            />
            {setting && <ConfigurationValueFields setting={setting} value={value} onChange={setValue} />}
          </>
        )}
        <LabeledSelect
          label="Level" help={GOVERNANCE_HELP.configurationLevel} value={level} placeholder={null}
          onChange={(next) => setLevel(next as ConfigurationLevel)} options={labelOptions(CONFIGURATION_LEVEL_LABEL)}
        />
        {kind !== "check" && (
          <LabeledSelect
            label="Action" placeholder={null} value={effective} disabled={checkOnly}
            help={[GOVERNANCE_HELP.configurationEnforcement, ...(setting?.check_only_reason ? [setting.check_only_reason] : [])].join("\n")}
            onChange={(next) => setEnforcement(next as ConfigurationEnforcement)} options={enforcementOptions}
          />
        )}
      </div>
    </Modal>
  );
}
