/**
 * Module: components/WorkLimitField
 *
 * The number of large operations an organisation may run at once, as typed text; reading it is `utils/workLimit`.
 *
 * Design decision: empty is meaningful (no limit, or "follow the default"), so the caller supplies the placeholder that says
 * which. External dependencies: `FieldShell`.
 */
import { useId } from "react";

import { FieldShell } from "./FieldHelp";

/**
 * @param label The caption.
 * @param help The help text for the `(?)` button.
 * @param value The typed text.
 * @param onChange Called with the typed text.
 * @param placeholder What an empty field means.
 * @param disabled Whether the field is read-only.
 */
export function WorkLimitField({
  label, help, value, onChange, placeholder, disabled,
}: { label: string; help: string; value: string; onChange: (value: string) => void; placeholder: string; disabled?: boolean }) {
  const id = useId();
  return (
    <FieldShell label={label} controlId={id} help={help}>
      <input
        id={id} className="input" type="number" min={1} max={1000} step={1} value={value} disabled={disabled} placeholder={placeholder}
        aria-label={label} onChange={(e) => onChange(e.target.value)} style={{ maxWidth: "14rem" }}
      />
    </FieldShell>
  );
}
