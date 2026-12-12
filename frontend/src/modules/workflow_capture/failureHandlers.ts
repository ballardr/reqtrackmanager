/**
 * Module: modules/workflow_capture/failureHandlers
 *
 * The steps that may handle a workflow's default failure, as the options of the "Failure handled by" list.
 *
 * Design decisions: a start event, an annotation or a data object cannot handle a failure; every other step may.
 */
import type { Step } from "./types";

/**
 * @param steps The workflow's steps.
 * @param codeOf Formats a step's stored code as the viewer sees it.
 * @returns The steps that may handle a default failure (every step except a start event, annotation or data object).
 */
export function failureHandlerOptions(steps: readonly Step[], codeOf: (uniqueCode: string) => string) {
  return steps
    .filter((step) => !["start_event", "annotation", "data_object"].includes(step.step_type))
    .map((step) => ({ value: step.id, label: `${codeOf(step.unique_code)} ${step.name}` }));
}
