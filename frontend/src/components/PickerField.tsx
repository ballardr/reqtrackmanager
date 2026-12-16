/**
 * Module: components/PickerField
 *
 * The shell of a form field whose choice is made in a panel: a caption with its `(?)` help, one button that shows the current
 * choice (a picture and its name) and opens the panel in a popover as wide as the field.
 *
 * Responsibilities:
 * - Draw the caption, the button (named "<label>: <choice>" for assistive technology) and the popover.
 * - Hold nothing of the choice: the caller says whether the panel is open and draws the panel, so a panel can close itself
 *   after a choice and a picker can reset what it shows each time it opens.
 *
 * Design decisions:
 * - The panel takes the width the popover gives it (`matchAnchor`), so it sets no minimum width of its own.
 * - Shared by the symbol picker of the Architecture module and the workflow step type chooser, so a picker looks and behaves
 *   alike wherever it is drawn.
 *
 * External dependencies: `FieldShell`, `Popover`.
 */
import { ChevronDown } from "lucide-react";
import { useId, useRef, type ReactNode } from "react";

import { FieldShell } from "./FieldHelp";
import { Popover } from "./Popover";

/**
 * @param label The field caption.
 * @param help The caption's `(?)` text.
 * @param choice The words of the current choice, for the button's accessible name.
 * @param picture What is drawn before the choice's name on the button, if anything.
 * @param open Whether the panel is open.
 * @param onOpenChange Called with the state the button or the popover asks for.
 * @param panelTitle The popover's accessible name.
 * @param disabled Makes the button unavailable.
 * @param required Marks the field required.
 * @param children The panel.
 */
export function PickerField({
  label, help, choice, picture, open, onOpenChange, panelTitle, disabled = false, required, children,
}: {
  label: string;
  help: string;
  choice: string;
  picture?: ReactNode;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  panelTitle: string;
  disabled?: boolean;
  required?: boolean;
  children: ReactNode;
}) {
  const trigger = useRef<HTMLButtonElement>(null);
  const triggerId = useId();
  return (
    <>
      <FieldShell label={label} controlId={triggerId} help={help} required={required}>
        <button
          id={triggerId} ref={trigger} type="button" className="input" aria-haspopup="dialog" aria-expanded={open} disabled={disabled}
          aria-label={`${label}: ${choice}`} onClick={() => onOpenChange(!open)}
          style={{ display: "flex", alignItems: "center", gap: "var(--space-2)", textAlign: "left", cursor: disabled ? "default" : "pointer" }}
        >
          {picture}
          <span style={{ flex: 1, minWidth: 0, overflowWrap: "anywhere" }}>{choice}</span>
          <ChevronDown size={14} aria-hidden="true" />
        </button>
      </FieldShell>
      {open && (
        <Popover anchorRef={trigger} onClose={() => onOpenChange(false)} title={panelTitle} matchAnchor>
          {children}
        </Popover>
      )}
    </>
  );
}
