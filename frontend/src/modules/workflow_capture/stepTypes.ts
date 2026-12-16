/**
 * Module: modules/workflow_capture/stepTypes
 *
 * What each step type means and how the type chooser tiers the types: a short common list first, the rest one level down
 * under their BPMN group.
 *
 * Responsibilities:
 * - `STEP_TYPE_MEANING`: one line per type naming what it is for, which is also the chooser's second line and the Type field's
 *   `(?)` text. The meanings of the types that wait for something say which type to use for what (a form, a reply, a timer).
 * - `stepTypeTiers`: the common types in the order menus offer them, and the other types by group.
 *
 * Design decisions:
 * - The common list is the project's setting, resolved by the server and delivered on the workflow (`common_step_types`);
 *   `DEFAULT_COMMON_STEP_TYPES` is only what a form shows before any workflow is loaded (a story) and equals the server's
 *   default.
 * - Pure data and one pure function, so the chooser and the BPMN Add step menu tier the types alike.
 */
import { BPMN_TYPE_GROUPS, BPMN_TYPES } from "./bpmnNotation";
import { STEP_TYPE_LABEL, type StepType } from "./types";

/** The step types listed first when nobody has chosen another list; the server holds the same default. */
export const DEFAULT_COMMON_STEP_TYPES: readonly StepType[] = [
  "task", "user_task", "service_task", "event", "exclusive_gateway", "parallel_gateway",
];

/** What each type is for, in one sentence. */
export const STEP_TYPE_MEANING: Record<StepType, string> = {
  task: "Work of no particular kind.",
  user_task: "Work a person does through a form or screen, such as entering or approving information.",
  service_task: "Work a system does on its own.",
  manual_task: "Work a person does without a system.",
  send_task: "Sends a message to another participant.",
  receive_task: "Waits for a message or input from another participant before the work continues.",
  script_task: "A script the system runs.",
  business_rule_task: "A decision taken by stated rules.",
  event: "Something that happens, or that the flow waits for. Choose a trigger (message or input, timer or condition) to say what it waits for.",
  exclusive_gateway: "One of several paths is taken.",
  parallel_gateway: "Every path is taken.",
  inclusive_gateway: "One or more paths are taken.",
  event_based_gateway: "The path depends on which event happens first.",
  complex_gateway: "A path rule the other gateways cannot express.",
  transaction: "Steps that all succeed or are all undone.",
  adhoc_sub_process: "Steps carried out in no fixed order.",
  data_object: "Information a step uses or produces, such as a form or a document.",
  annotation: "A note.",
};

/** The Type field's `(?)` text: what the field is, then each type and what it means, one per line. */
export function stepTypeHelpText(): string {
  const lines = BPMN_TYPES.map((type) => `${STEP_TYPE_LABEL[type]}: ${STEP_TYPE_MEANING[type]}`);
  return [
    "What the step is, after BPMN 2.0. The common types are listed first; the others are under More types.",
    ...lines,
    "A step that calls a workflow is drawn as a call activity, and a step with child steps as a sub-process.",
  ].join("\n");
}

/** The types of the chooser in two tiers. */
export interface StepTypeTiers {
  /** The common types, in the order menus offer them. */
  common: StepType[];
  /** The other types, by group, leaving out a group with none. */
  more: { group: string; types: StepType[] }[];
}

/**
 * @param common The common types (the project's setting).
 * @returns The common types in menu order, and every other type under its group.
 */
export function stepTypeTiers(common: readonly StepType[]): StepTypeTiers {
  const wanted = new Set(common);
  return {
    common: BPMN_TYPES.filter((type) => wanted.has(type)),
    more: BPMN_TYPE_GROUPS
      .map(({ group, types }) => ({ group, types: types.filter((type) => !wanted.has(type)) }))
      .filter(({ types }) => types.length > 0),
  };
}
