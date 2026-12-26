/**
 * Module: components/RadioGroupField
 *
 * A captioned group of native radio buttons for a choice whose options differ in what they do, so every option stays on
 * screen and can be compared before one is chosen.
 *
 * Responsibilities: draw the caption with its field help, one radio per option and, where an option has one, a short line
 * saying what choosing it does; report the chosen value. It holds no state.
 *
 * Design decisions: the line describing an option is linked to its radio with `aria-describedby` rather than placed inside
 * the label, so the radio's accessible name is the option's own label. A short closed set with nothing to explain per
 * option uses `ChoiceButtons`; a long list uses `LabeledSelect`.
 *
 * Dependencies: `FieldCaption`.
 */
import { useId } from "react";

import { FieldCaption, type FieldHelpProps } from "./FieldHelp";

export interface RadioOption<V extends string> {
  value: V;
  label: string;
  /** What choosing the option does, in a few words. */
  description?: string;
}

/**
 * @param label The group's caption and accessible name.
 * @param value The chosen option's value.
 * @param options The options in display order.
 * @param onChange Called with the chosen value.
 * @param disabled Disables every radio.
 * @returns The field.
 */
export function RadioGroupField<V extends string>({
  label, value, options, onChange, disabled, help, required,
}: FieldHelpProps & {
  label: string;
  value: V;
  options: RadioOption<V>[];
  onChange: (value: V) => void;
  disabled?: boolean;
}) {
  const id = useId();
  return (
    <div className="stack" style={{ gap: "var(--space-1)" }}>
      <FieldCaption label={label} help={help} required={required} />
      <div role="radiogroup" aria-label={label} aria-required={required} className="stack" style={{ gap: "var(--space-2)" }}>
        {options.map((option) => {
          const describedBy = option.description ? `${id}-${option.value}` : undefined;
          return (
            <div key={option.value} className="radio-option">
              <label className="checkbox-label" data-stress-row>
                <input
                  type="radio" name={id} value={option.value} checked={option.value === value} disabled={disabled}
                  aria-describedby={describedBy} onChange={() => onChange(option.value)}
                />
                <span>{option.label}</span>
              </label>
              {option.description && <span id={describedBy} className="text-muted radio-option__description">{option.description}</span>}
            </div>
          );
        })}
      </div>
    </div>
  );
}
