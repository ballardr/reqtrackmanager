/**
 * Module: components/ColumnChooser
 *
 * The one control for choosing which optional columns a list shows: an icon button opening a popover with a
 * checkbox per column, the always-on columns (Name, Code, Status) ticked and locked (so a person sees why they cannot be unticked),
 * and a reset to the defaults. Changes apply as ticked, with no Save. The list owns the choice (`useColumnChoice`
 * remembers it per person); a non-default choice gets an accent border on the button, as `SettingsPopoverButton`.
 *
 * Dependencies: `Popover`, `Tooltip`, `CheckboxField`, `lucide-react`.
 */
import { Columns3 } from "lucide-react";
import { useRef, useState } from "react";

import { useStrings } from "../context/TerminologyContext";
import { CheckboxField } from "./FormFields";
import { Popover } from "./Popover";
import { Tooltip } from "./Tooltip";

/** A column the person can show or hide. */
export interface ChooserColumn {
  id: string;
  label: string;
}

/**
 * @param columns The optional columns, in the order the list draws them.
 * @param visible The ids of the columns now shown.
 * @param onToggle Called with a column id and whether it should now be shown.
 * @param onReset Called to return to the list's default columns.
 * @param isDefault True when the shown columns are the defaults (the reset is then disabled).
 * @param alwaysOn The label (or labels) of the columns that cannot be hidden (usually Name), each shown ticked and locked.
 * @param size `sm` for a chooser beside small buttons (a settings group's actions); the default is the toolbar size.
 */
export function ColumnChooser({
  columns, visible, onToggle, onReset, isDefault, alwaysOn, size,
}: {
  columns: ChooserColumn[];
  visible: readonly string[];
  onToggle: (id: string, shown: boolean) => void;
  onReset: () => void;
  isDefault: boolean;
  alwaysOn: string | readonly string[];
  size?: "sm";
}) {
  const text = useStrings().columnChooser;
  const [open, setOpen] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);
  return (
    <>
      <Tooltip label={text.label}>
        <button
          ref={triggerRef} type="button" className={`btn btn-icon${size === "sm" ? " btn-sm" : ""}${isDefault ? "" : " btn-marked"}`}
          aria-label={text.label} aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen((o) => !o)}
        >
          <Columns3 size={16} aria-hidden="true" />
        </button>
      </Tooltip>
      {open && (
        <Popover anchorRef={triggerRef} title={text.title} onClose={() => setOpen(false)} fit>
          <div className="stack" style={{ gap: "var(--space-2)" }}>
            {[alwaysOn].flat().map((label) => (
              <CheckboxField key={label} label={label} checked onChange={() => {}} disabled title={text.alwaysOn} helpNotNeeded />
            ))}
            {columns.map((c) => (
              <CheckboxField key={c.id} label={c.label} checked={visible.includes(c.id)} onChange={(shown) => onToggle(c.id, shown)} helpNotNeeded />
            ))}
            <button type="button" className="btn btn-sm" disabled={isDefault} onClick={onReset}>{text.reset}</button>
          </div>
        </Popover>
      )}
    </>
  );
}
