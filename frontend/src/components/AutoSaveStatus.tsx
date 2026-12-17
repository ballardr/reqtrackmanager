/**
 * Module: components/AutoSaveStatus
 *
 * The controls of an editor that saves automatically: a quiet status line saying where the work is, the buttons that
 * apply, and the Auto-save switch. The status line is the feedback of an automatic save; a toast every few seconds
 * would be noise. It holds no state: the caller chooses the one sentence that is true now.
 */
import type { ReactNode } from "react";

import { ToggleField } from "./FormFields";

/**
 * @param statusLabel The status line's accessible name.
 * @param status What is true now.
 * @param problem Whether the status reports something not saved that needs attention.
 * @param autosave Whether Auto-save is on.
 * @param onAutosave Changes it.
 * @param toggleLabel The switch's caption.
 * @param help What the switch does, in both positions.
 * @param children Buttons that apply to the present state.
 */
export function AutoSaveStatus({
  statusLabel, status, problem = false, autosave, onAutosave, toggleLabel, help, children,
}: {
  statusLabel: string;
  status: string;
  problem?: boolean;
  autosave: boolean;
  onAutosave: (next: boolean) => void;
  toggleLabel: string;
  help: string;
  children?: ReactNode;
}) {
  return (
    <div className="autosave-status">
      <span role="status" aria-label={statusLabel} className="text-muted autosave-status__text" style={problem ? { color: "var(--color-danger)" } : undefined}>
        {status}
      </span>
      {children}
      <ToggleField label={toggleLabel} checked={autosave} onChange={onAutosave} help={help} />
    </div>
  );
}
