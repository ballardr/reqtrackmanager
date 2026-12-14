/**
 * Module: modules/workflow_capture/typeChoice
 *
 * The options of a workflow's Type field and the help that describes them.
 *
 * Design decisions:
 * - A saved workflow names its type by the id of the list entry it took, which stays the entry's id once it has been used;
 *   an id the list does not have (a disabled type) is matched by name, and shown as an extra option so the form
 *   still displays what is stored.
 * - The help lists every offered type with its definition, one per line, so the types can be compared before choosing.
 */
import type { WorkflowTypeOption } from "./types";

/** The select's options and the chosen value. */
export interface TypeSelection {
  options: WorkflowTypeOption[];
  /** The id of the chosen option, or an empty string for none. */
  value: string;
}

/**
 * @param offered The enabled types of the scope.
 * @param id The form's chosen id (or the saved one), or `null`.
 * @param savedName The name of the saved workflow's type, or `null`.
 * @returns The options (with the saved type added when the list does not offer it) and the chosen value.
 */
export function typeSelection(offered: WorkflowTypeOption[], id: string | null, savedName: string | null): TypeSelection {
  if (id === null) return { options: offered, value: "" };
  if (offered.some((option) => option.id === id)) return { options: offered, value: id };
  const byName = savedName === null ? undefined : offered.find((option) => option.name.toLowerCase() === savedName.toLowerCase());
  if (byName) return { options: offered, value: byName.id };
  if (savedName === null) return { options: offered, value: "" };
  const kept: WorkflowTypeOption = {
    id, name: savedName, display_order: Number.MAX_SAFE_INTEGER, is_enabled: false, source: "org", definition: null,
  };
  return { options: [...offered, kept], value: id };
}

/**
 * @param options The options of the select.
 * @returns The `(?)` text: what the field is, then each type and what it means.
 */
export function typeHelp(options: WorkflowTypeOption[]): string {
  const lines = options.map((option) => (option.definition ? `${option.name}: ${option.definition}` : option.name));
  const intro = "What kind of workflow this is. A type can narrow Traceability rules and who may approve; it cannot be changed while the workflow is Approved.";
  return lines.length === 0 ? intro : `${intro}\n${lines.join("\n")}`;
}
