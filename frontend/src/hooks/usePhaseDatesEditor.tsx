/**
 * Module: hooks/usePhaseDatesEditor
 *
 * Setting the expected dates of every status of a stage, or of a component's track through it: opens
 * `PhaseDatesEditor` and saves the changed ones together with `PUT .../stages/{id}/phase-plans`.
 *
 * Time shape: calendar dates in the planner's own day; the server stores them as plain dates.
 */
import { useState, type ReactNode } from "react";

import { api } from "../api/client";
import { PhaseDatesEditor, type StatusRange } from "../components/PhaseDatesEditor";
import { useStrings } from "../context/TerminologyContext";
import { toErrorMessage } from "../context/ToastContext";
import type { StatusDates } from "../utils/deliveryPlan";

/** The stage or track being scheduled and what its statuses hold now. */
export interface PhaseDatesTarget {
  stageId: string;
  /** Null for the stage's own statuses. */
  componentId: string | null;
  /** The dialog title. */
  title: string;
  statuses: StatusDates[];
}

/**
 * @param base The project's API base (`/api/v1/projects/{id}`).
 * @param onSaved Called after a successful save, so the host reloads.
 * @returns `open` to start editing and `dialog`, the editor element to render once.
 */
export function usePhaseDatesEditor(base: string, onSaved: () => void): { open: (target: PhaseDatesTarget) => void; dialog: ReactNode } {
  const strings = useStrings();
  const [target, setTarget] = useState<PhaseDatesTarget | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function save(ranges: StatusRange[]) {
    if (!target) return;
    setError(null);
    if (ranges.length === 0) {
      setTarget(null);
      return;
    }
    try {
      await api.put(`${base}/stages/${target.stageId}/phase-plans`, { component_id: target.componentId, ranges });
    } catch (err) {
      setError(toErrorMessage(err, strings.mutation.failure("save", strings.phaseSchedule.nounPlan)));
      return;
    }
    setTarget(null);
    onSaved();
  }

  const dialog = target && (
    <PhaseDatesEditor
      title={target.title} statuses={target.statuses} error={error}
      onCancel={() => setTarget(null)} onSave={(ranges) => void save(ranges)}
    />
  );
  return { open: (next) => { setError(null); setTarget(next); }, dialog };
}
