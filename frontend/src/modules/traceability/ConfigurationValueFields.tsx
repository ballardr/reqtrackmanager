/**
 * Module: modules/traceability/ConfigurationValueFields
 *
 * The fields that choose the value a setting requirement asks for, drawn from what the setting accepts: a list of choices
 * for a choice, a multi-select for a set and one field per entry for a mapping.
 *
 * Responsibilities: show the value and report each change as a whole value of the setting's type; hold no state.
 *
 * Design decisions: an entry of a mapping left empty is not required, so a mapping value holds only the entries a person
 * filled in; the dialog refuses to save an empty one.
 *
 * Dependencies: `LabeledSelect`, `MultiSelectDropdown`, `TextField`.
 */
import { FieldCaption } from "../../components/FieldHelp";
import { TextField } from "../../components/FormFields";
import { LabeledSelect } from "../../components/LabeledSelect";
import { MultiSelectDropdown } from "../../components/MultiSelectDropdown";
import type { ConfigurationSetting, ConfigurationValue } from "./types";

/**
 * @param setting The setting the requirement names.
 * @param value The value being chosen, `null` before one is.
 * @param onChange Called with the whole value after any change.
 */
export function ConfigurationValueFields({
  setting, value, onChange,
}: {
  setting: ConfigurationSetting;
  value: ConfigurationValue | null;
  onChange: (next: ConfigurationValue) => void;
}) {
  if (setting.value_type === "choice") {
    return (
      <LabeledSelect
        label="Required value" required help={setting.description} value={typeof value === "string" ? value : ""}
        onChange={onChange} options={setting.choices.map((c) => ({ value: c.value, label: c.label }))}
      />
    );
  }
  if (setting.value_type === "set") {
    const chosen = Array.isArray(value) ? value : [];
    return (
      <div className="stack" style={{ gap: "var(--space-1)" }}>
        <FieldCaption label="Required values" help={setting.description} required />
        <MultiSelectDropdown
          triggerLabel="Required values" emptyLabel="None chosen"
          options={setting.choices.map((choice) => {
            const checked = chosen.includes(choice.value);
            return {
              value: choice.value, label: choice.label, checked, optionLabel: choice.label,
              onToggle: () => onChange(setting.choices.map((c) => c.value).filter((v) => (v === choice.value ? !checked : chosen.includes(v)))),
            };
          })}
        />
      </div>
    );
  }
  const entries = value !== null && typeof value === "object" && !Array.isArray(value) ? value : {};
  const set = (key: string, text: string) => {
    const next = { ...entries };
    if (text === "") delete next[key];
    else next[key] = text;
    onChange(next);
  };
  return (
    <>
      {setting.entries.map((entry) => (
        entry.choices.length > 0 ? (
          <LabeledSelect
            key={entry.key} label={entry.label} help={setting.description} value={entries[entry.key] ?? ""} placeholder="Not required"
            onChange={(next) => set(entry.key, next)} options={entry.choices.map((c) => ({ value: c.value, label: c.label }))}
          />
        ) : (
          <TextField
            key={entry.key} label={entry.label} help={setting.description} value={entries[entry.key] ?? ""}
            onChange={(next) => set(entry.key, next)} placeholder="Not required" inputProps={{ maxLength: 100 }}
          />
        )
      ))}
    </>
  );
}
