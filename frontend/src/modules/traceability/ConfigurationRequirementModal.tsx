/**
 * Module: modules/traceability/ConfigurationRequirementModal
 *
 * The dialog that adds or edits one configuration requirement. What is required (a module, a type name, a setting value or a
 * check) is chosen before the dialog opens, so it asks only the questions of that kind, and a summary sentence states what the
 * requirement will do as it stands.
 *
 * Responsibilities:
 * - Hold the draft of one requirement and hand it back; change nothing else.
 * - Offer each answer to "what happens when a project does not meet it" and each level with its effect on screen.
 *
 * Design decisions: a check is only ever reported, and so is a setting that names why it cannot be changed, so neither
 * offers a choice of action; the summary gives the reason. A type name is typed, with the names that exist suggested, since
 * a requirement may ask for one that is still to be added. A dialog opened from a suggestion starts with what it asks for and
 * still adds a new requirement.
 *
 * Dependencies: `LabeledSelect`, `TextField`, `RadioGroupField`, `ConfigurationValueFields`, `policyText`.
 */
import { useId, useState } from "react";

import { FormActions } from "../../components/FormActions";
import { TextField } from "../../components/FormFields";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Modal } from "../../components/Modal";
import { RadioGroupField } from "../../components/RadioGroupField";
import { ConfigurationValueFields } from "./ConfigurationValueFields";
import { GOVERNANCE_HELP } from "./help";
import { requirementSummary } from "./policyText";
import {
  ADD_REQUIREMENT_TITLE, CONFIGURATION_ENFORCEMENTS, CONFIGURATION_LEVEL_LABEL, CONFIGURATION_LEVELS, enforcementLabel, type RequirementKind, type ConfigurationCheck, type ConfigurationEnforcement,
  type ConfigurationLevel, type ConfigurationModule, type ConfigurationRequirement, type ConfigurationSetting,
  type ConfigurationType, type ConfigurationValue,
} from "./types";

const EDIT_TITLE: Record<RequirementKind, string> = {
  module: "Edit module requirement",
  type: "Edit type name requirement",
  setting: "Edit setting requirement",
  check: "Edit check requirement",
};

const LEVEL_EFFECT: Record<ConfigurationLevel, string> = {
  informational: "Counted in the project's governance health.",
  warning: "Counted and highlighted.",
  required: "Also refuses a stage or manual baseline until it is met.",
};

/** The question that asks what is done beyond reporting; a check is never asked it. */
const ENFORCEMENT_QUESTION: Record<Exclude<RequirementKind, "check">, string> = {
  module: "When a project does not have it on",
  type: "When a project does not offer it",
  setting: "When a project does not hold the value",
};

const ENFORCEMENT_EFFECT: Record<Exclude<RequirementKind, "check">, Record<ConfigurationEnforcement, string>> = {
  module: {
    check: "The project is reported. Nothing is changed.",
    apply: "Switched on once. The project may switch it off later.",
    lock: "Switched on and kept on. The project cannot switch it off.",
  },
  type: {
    check: "The project is reported. Nothing is changed.",
    apply: "Added once where it is missing. The project may change it later.",
    lock: "Added and kept. The project cannot rename, hide or delete it.",
  },
  setting: {
    check: "The project is reported. Nothing is changed.",
    apply: "The value is written once. The project may change it later.",
    lock: "The value is written and kept. The project cannot weaken it.",
  },
};

/**
 * @param kind What is required.
 * @param initial The requirement being edited, `null` for a new one.
 * @param suggested What a new requirement starts with, where the dialog opens from a suggestion.
 * @param modules The modules a requirement may name.
 * @param checks The checks a requirement may name.
 * @param settings The settings a requirement may name.
 * @param types The record types a requirement may name a type of.
 * @param ownedByProfile Whether the row belongs to a profile, which the summary sentence speaks of.
 * @param onSave Called with the requirement.
 * @param onClose Closes the dialog.
 * @returns The dialog.
 */
export function ConfigurationRequirementModal({
  kind, initial, suggested, modules, checks, settings, types, ownedByProfile, onSave, onClose,
}: {
  kind: RequirementKind;
  initial: ConfigurationRequirement | null;
  suggested?: Pick<ConfigurationRequirement, "key" | "sub_component">;
  modules: ConfigurationModule[];
  checks: ConfigurationCheck[];
  settings: ConfigurationSetting[];
  types: ConfigurationType[];
  ownedByProfile: boolean;
  onSave: (row: ConfigurationRequirement) => void;
  onClose: () => void;
}) {
  const [key, setKey] = useState((initial ?? suggested)?.key ?? "");
  const [part, setPart] = useState((initial ?? suggested)?.sub_component ?? "");
  const [value, setValue] = useState<ConfigurationValue | null>(initial?.value ?? null);
  const [level, setLevel] = useState<ConfigurationLevel>(initial?.level ?? "required");
  const [enforcement, setEnforcement] = useState<ConfigurationEnforcement>(initial?.enforcement ?? "check");
  const namesId = useId();
  const parts = kind === "module" ? modules.find((m) => m.key === key)?.parts ?? [] : [];
  const setting = kind === "setting" ? settings.find((s) => s.key === key) : undefined;
  const names = types.find((t) => t.key === key)?.names ?? [];
  const checkOnly = kind === "check" || setting?.check_only_reason != null;
  const effective: ConfigurationEnforcement = checkOnly ? "check" : enforcement;
  const filled = value !== null && (typeof value === "string" ? value !== "" : Array.isArray(value) ? value.length > 0 : Object.keys(value).length > 0);
  const named = part.trim();
  const complete = key !== "" && (kind !== "setting" || filled) && (kind !== "type" || named !== "");
  const draft: ConfigurationRequirement = {
    kind, key, sub_component: named || null, level, enforcement: effective, ...(kind === "setting" ? { value } : {}),
  };

  return (
    <Modal title={initial ? EDIT_TITLE[kind] : ADD_REQUIREMENT_TITLE[kind]} onClose={onClose}>
      <div className="stack">
        <FormActions onCancel={onClose} saveLabel={initial ? "Save" : "Add"} saveDisabled={!complete} onSave={() => onSave(draft)} />
        {kind === "module" && (
          <>
            <LabeledSelect
              label="Module" help={GOVERNANCE_HELP.configurationModule} value={key} required
              onChange={(next) => { setKey(next); setPart(""); }}
              options={modules.map((m) => ({ value: m.key, label: m.name }))}
            />
            {parts.length > 0 && (
              <LabeledSelect
                label="Part" help={GOVERNANCE_HELP.configurationPart} value={part} onChange={setPart}
                placeholder="The whole module" options={parts.map((p) => ({ value: p.key, label: p.name }))}
              />
            )}
          </>
        )}
        {kind === "type" && (
          <>
            <LabeledSelect
              label="Record type" help={GOVERNANCE_HELP.configurationType} value={key} required onChange={setKey}
              options={types.map((t) => ({ value: t.key, label: t.name }))}
            />
            <TextField
              label="Type name" help={GOVERNANCE_HELP.configurationTypeName} value={part} required onChange={setPart}
              inputProps={{ maxLength: 100, list: namesId, autoComplete: "off" }}
            />
            <datalist id={namesId}>{names.map((name) => <option key={name} value={name} />)}</datalist>
          </>
        )}
        {kind === "check" && (
          <LabeledSelect
            label="Check" value={key} onChange={setKey} required
            help={[GOVERNANCE_HELP.configurationCheck, ...checks.map((c) => `${c.name}: ${c.description}`)].join("\n")}
            options={checks.map((c) => ({ value: c.key, label: c.name }))}
          />
        )}
        {kind === "setting" && (
          <>
            <LabeledSelect
              label="Setting" required value={key} onChange={(next) => { setKey(next); setValue(null); }}
              help={[GOVERNANCE_HELP.configurationSetting, ...settings.map((s) => `${s.name}: ${s.description}`)].join("\n")}
              options={settings.map((s) => ({ value: s.key, label: s.name }))}
            />
            {setting && <ConfigurationValueFields setting={setting} value={value} onChange={setValue} />}
          </>
        )}
        {kind !== "check" && !checkOnly && (
          <RadioGroupField
            label={ENFORCEMENT_QUESTION[kind]}
            helpNotNeeded value={enforcement} onChange={setEnforcement}
            options={CONFIGURATION_ENFORCEMENTS.map((mode) => ({ value: mode, label: enforcementLabel(kind, mode), description: ENFORCEMENT_EFFECT[kind][mode] }))}
          />
        )}
        <RadioGroupField
          label="Level" helpNotNeeded value={level} onChange={setLevel}
          options={CONFIGURATION_LEVELS.map((l) => ({ value: l, label: CONFIGURATION_LEVEL_LABEL[l], description: LEVEL_EFFECT[l] }))}
        />
        {complete && (
          <p role="status" style={{ margin: 0, overflowWrap: "anywhere" }}>
            {requirementSummary(draft, modules, checks, settings, types, ownedByProfile)}
          </p>
        )}
      </div>
    </Modal>
  );
}
