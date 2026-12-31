/**
 * Module: modules/architecture/stateMachineFieldValues
 *
 * Pure helpers of the state machine diagram form: the blank values, the values of an existing diagram and the fields an edit
 * changed (the update sends only those).
 */
import type { StateMachineFieldValues } from "./types";

/** @returns A blank state machine diagram form; `elementId` preselects the element. */
export function blankStateMachineValues(elementId = ""): StateMachineFieldValues {
  return { name: "", description: "", element_id: elementId, folder_id: null };
}

/** @param diagram A state machine diagram. @returns Its editable fields. */
export function valuesFromStateMachine(diagram: StateMachineFieldValues): StateMachineFieldValues {
  return { name: diagram.name, description: diagram.description, element_id: diagram.element_id, folder_id: diagram.folder_id };
}

/** The fields whose value differs between `before` and `after`. */
export function diffStateMachineFields(before: StateMachineFieldValues, after: StateMachineFieldValues): Partial<StateMachineFieldValues> {
  return Object.fromEntries(
    Object.entries(after).filter(([key, value]) => before[key as keyof StateMachineFieldValues] !== value),
  ) as Partial<StateMachineFieldValues>;
}
