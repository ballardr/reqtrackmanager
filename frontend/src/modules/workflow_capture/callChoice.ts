/**
 * Module: modules/workflow_capture/callChoice
 *
 * The values of the field that chooses the workflow a step calls (`CallSelect`), and what they mean to an edit.
 */
import type { CallRef, CallTarget } from "./types";

export const CALL_UNAVAILABLE_TEXT = "A workflow that is not available to you";

/** The choice that stands for a call to a workflow the viewer cannot open: it leaves the call as it is. */
export const KEEP_UNAVAILABLE = "unavailable";

/** The choice a call field starts on. */
export const callChoiceOf = (call: CallRef | null | undefined): string => (
  !call ? "" : call.locked ? KEEP_UNAVAILABLE : call.workflow_id ?? ""
);

/** The reference a step carries for a target the person chose. */
export const callOfTarget = (target: CallTarget): CallRef => ({
  locked: false, workflow_id: target.workflow_id, unique_code: target.unique_code, title: target.title,
  project_id: target.project_id, organization_id: target.organization_id, status: target.status,
  from_project_code: target.from_project_code,
});

/**
 * The call a step has after a choice: `undefined` leaves it as it is, `null` removes it.
 *
 * @param current The call the step has now.
 * @param chosen The choice (`callChoiceOf`'s values, or a target's workflow id).
 * @param targets The workflows that can be called.
 */
export function callAfter(current: CallRef | null, chosen: string, targets: readonly CallTarget[]): CallRef | null | undefined {
  if (chosen === callChoiceOf(current) || chosen === KEEP_UNAVAILABLE) return undefined;
  if (!chosen) return null;
  const target = targets.find((t) => t.workflow_id === chosen);
  return target ? callOfTarget(target) : undefined;
}
