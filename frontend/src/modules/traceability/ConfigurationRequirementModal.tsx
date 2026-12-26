/**
 * Module: modules/traceability/ConfigurationRequirementModal
 *
 * The dialog that adds or edits one configuration requirement. What is required (a module, a setting value or a check) is
 * chosen before the dialog opens, so it asks only the questions of that kind, and a summary sentence states what the
 * requirement will do as it stands.
 *
 * Responsibilities:
 * - Hold the draft of one requirement and hand it back; change nothing else.
 * - Offer each answer to "what happens when a project does not meet it" and each level with its effect on screen.
 *
 * Design decisions: a check is only ever reported, and so is a setting that names why it cannot be changed, so neither
 * offers a choice of action; the summary gives the reason. A project's own rows offer no lock.
 *
 * Dependencies: `LabeledSelect`, `RadioGroupField`, `ConfigurationValueFields`, `policyText`.
 */
import { useState } from "react";

import { FormActions } from "../../components/FormActions";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Modal } from "../../components/Modal";
import { RadioGroupField } from "../../components/RadioGroupField";
import { ConfigurationValueFields } from "./ConfigurationValueFields";
import { GOVERNANCE_HELP } from "./help";
import { requirementSummary } from "./policyText";
import {
  ADD_REQUIREMENT_TITLE, CONFIGURATION_LEVEL_LABEL, CONFIGURATION_LEVELS, enforcementLabel, type RequirementKind, type ConfigurationCheck, type ConfigurationEnforcement,
  type ConfigurationLevel, type ConfigurationModule, type ConfigurationRequirement, type ConfigurationSetting,
  type ConfigurationValue,
} from "./types";

const EDIT_TITLE: Record<RequirementKind, string> = {
  module: "Edit module requirement",
  setting: "Edit setting requirement",
  check: "Edit check requirement",
};

const LEVEL_EFFECT: Record<ConfigurationLevel, string> = {
  informational: "Counted in the project's governance health.",
  warning: "Counted and highlighted.",
  required: "Also refuses a stage or manual baseline until it is met.",
};

const ENFORCEMENT_EFFECT: Record<"module" | "setting", Record<ConfigurationEnforcement, string>> = {
  module: {
    check: "The project is reported. Nothing is changed.",
    apply: "Switched on once. The project may switch it off later.",
    lock: "Switched on and kept on. The project cannot switch it off.",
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
 * @param modules The modules a requirement may name.
 * @param checks The checks a requirement may name.
 * @param settings The settings a requirement may name.
 * @param ownedByProfile Whether the row belongs to a profile, which may lock.
 * @param onSave Called with the requirement.
 * @param onClose Closes the dialog.
 * @returns The dialog.
 */
export function ConfigurationRequirementModal({
  kind, initial, modules, checks, settings, ownedByProfile, onSave, onClose,
}: {
  kind: RequirementKind;
  initial: ConfigurationRequirement | null;
  modules: ConfigurationModule[];
  checks: ConfigurationCheck[];
  settings: ConfigurationSetting[];
  ownedByProfile: boolean;
  onSave: (row: ConfigurationRequirement) => void;
  onClose: () => void;
}) {
  const [key, setKey] = useState(initial?.key ?? "");
  const [part, setPart] = useState(initial?.sub_component ?? "");
  const [value, setValue] = useState<ConfigurationValue | null>(initial?.value ?? null);
  const [level, setLevel] = useState<ConfigurationLevel>(initial?.level ?? "required");
  const [enforcement, setEnforcement] = useState<ConfigurationEnforcement>(initial?.enforcement ?? "check");
  const parts = kind === "module" ? modules.find((m) => m.key === key)?.parts ?? [] : [];
  const setting = kind === "setting" ? settings.find((s) => s.key === key) : undefined;
  const checkOnly = kind === "check" || setting?.check_only_reason != null;
  const effective: ConfigurationEnforcement = checkOnly ? "check" : enforcement;
  const filled = value !== null && (typeof value === "string" ? value !== "" : Array.isArray(value) ? value.length > 0 : Object.keys(value).length > 0);
  const complete = key !== "" && (kind !== "setting" || filled);
  const draft: ConfigurationRequirement = {
    kind, key, sub_component: part || null, level, enforcement: effective, ...(kind === "setting" ? { value } : {}),
  };
  const modes = ownedByProfile ? ["check", "apply", "lock"] as const : ["check", "apply"] as const;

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
        {(kind === "module" || (kind === "setting" && !checkOnly)) && (
          <RadioGroupField
            label={kind === "module" ? "When a project does not have it on" : "When a project does not hold the value"}
            helpNotNeeded value={enforcement} onChange={setEnforcement}
            options={modes.map((mode) => ({ value: mode, label: enforcementLabel(kind, mode), description: ENFORCEMENT_EFFECT[kind === "module" ? "module" : "setting"][mode] }))}
          />
        )}
        <RadioGroupField
          label="Level" helpNotNeeded value={level} onChange={setLevel}
          options={CONFIGURATION_LEVELS.map((l) => ({ value: l, label: CONFIGURATION_LEVEL_LABEL[l], description: LEVEL_EFFECT[l] }))}
        />
        {complete && (
          <p role="status" style={{ margin: 0, overflowWrap: "anywhere" }}>
            {requirementSummary(draft, modules, checks, settings, ownedByProfile)}
          </p>
        )}
      </div>
    </Modal>
  );
}
