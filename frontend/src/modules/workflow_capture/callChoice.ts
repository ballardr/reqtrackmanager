/**
 * Module: modules/workflow_capture/callChoice
 *
 * The values of the field that chooses the diagram a step calls (`CallSelect`), and what they mean to a save.
 */
import type { CallRef } from "./types";

export const CALL_UNAVAILABLE_TEXT = "A diagram that is not available to you";

/** The choice that stands for a call to a diagram the viewer cannot open: it leaves the call as it is. */
export const KEEP_UNAVAILABLE = "unavailable";

/** The choice a call field starts on. */
export const callChoiceOf = (call: CallRef | null | undefined): string => (
  !call ? "" : call.locked ? KEEP_UNAVAILABLE : call.diagram_id ?? ""
);

/** What to send for a choice: `undefined` leaves the call as it is. */
export function calledDiagramChange(initial: string, chosen: string): string | null | undefined {
  return chosen === initial || chosen === KEEP_UNAVAILABLE ? undefined : chosen || null;
}
