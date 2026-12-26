/**
 * Module: hooks/usePhaseDatesEditor
 *
 * Setting the expected dates of every status of a stage, or of a component's track through it: opens
 * `PhaseDatesEditor` and saves the changed ones together with `PUT .../stages/{id}/phase-plans`. `apply` saves a set of
 * changed ranges without the dialog (a drag on the calendar), through the same request, and reports the result in a toast.
 *
 * Time shape: calendar dates in the planner's own day; the server stores them as plain dates.
 */
import { useState, type ReactNode } from "react";

import { api } from "../api/client";
import { PhaseDatesEditor, type StatusRange } from "../components/PhaseDatesEditor";
import { useStrings } from "../context/TerminologyContext";
import { toErrorMessage, useToast } from "../context/ToastContext";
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
 * @param onSaved Called after a successful save, so the host reloads; `apply` settles when the promise it returns does.
 * @returns `open` to start editing, `dialog`, the editor element to render once, and `apply` to save changed ranges directly.
 */
export function usePhaseDatesEditor(base: string, onSaved: () => void | Promise<void>): {
  open: (target: PhaseDatesTarget) => void;
  dialog: ReactNode;
  apply: (target: { stageId: string; componentId: string | null }, ranges: StatusRange[]) => Promise<void>;
} {
  const strings = useStrings();
  const { showToast } = useToast();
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
    await onSaved();
  }

  async function apply(on: { stageId: string; componentId: string | null }, ranges: StatusRange[]) {
    if (ranges.length === 0) return;
    try {
      await api.put(`${base}/stages/${on.stageId}/phase-plans`, { component_id: on.componentId, ranges });
    } catch (err) {
      showToast(toErrorMessage(err, strings.mutation.failure("save", strings.phaseSchedule.nounPlan)), "error");
      await onSaved();
      return;
    }
    showToast(strings.mutation.success(strings.phaseSchedule.nounPlan, strings.mutation.past.save));
    await onSaved();
  }

  const dialog = target && (
    <PhaseDatesEditor
      title={target.title} statuses={target.statuses} error={error}
      onCancel={() => setTarget(null)} onSave={(ranges) => void save(ranges)}
    />
  );
  return { open: (next) => { setError(null); setTarget(next); }, dialog, apply };
}
