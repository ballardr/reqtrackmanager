/**
 * Module: modules/workflow_capture/bpmnNotation
 *
 * What BPMN 2.0 notation says that the BPMN view relies on: the groups of step types a person chooses from, the size each
 * element is drawn at, which connections the notation allows between two kinds of element, and what an unnamed
 * element is called.
 *
 * Design decisions:
 * - Pure tables and one pure function. The server holds the same tables (`bpmn_notation.py`); `bpmnCases.json` holds the
 *   cases both are tested against.
 * - A step that calls a workflow is drawn as a call activity and a step with children as a sub-process, so the drawn
 *   types (`DrawnType`) have two more members than the types a person chooses (`StepType`).
 */
import type { DrawnType } from "./outline";
import { STEP_TYPE_LABEL, type FlowKind, type StepType } from "./types";

/** What a connection's end is: a drawn type, a pool, or an element that is not a step. */
export type BpmnEndType = DrawnType | "pool" | "other";

export const ACTIVITY_TYPES: readonly StepType[] = [
  "task", "user_task", "service_task", "manual_task", "script_task", "business_rule_task", "send_task", "receive_task",
  "transaction", "adhoc_sub_process",
];
export const EVENT_TYPES: readonly StepType[] = ["start_event", "intermediate_event", "end_event"];
export const GATEWAY_TYPES: readonly StepType[] = [
  "exclusive_gateway", "parallel_gateway", "inclusive_gateway", "event_based_gateway", "complex_gateway",
];
export const ARTEFACT_TYPES: readonly StepType[] = ["data_object", "annotation"];

/** The activities as drawn, with the two a step becomes by calling or having children. */
const DRAWN_ACTIVITIES: readonly DrawnType[] = [...ACTIVITY_TYPES, "call_activity", "sub_process"];
export const isDrawnActivity = (type: DrawnType): boolean => DRAWN_ACTIVITIES.includes(type);

/** The types in the order menus offer them, by group. */
export const BPMN_TYPE_GROUPS: readonly { group: string; types: readonly StepType[] }[] = [
  { group: "Activities", types: ACTIVITY_TYPES },
  { group: "Events", types: EVENT_TYPES },
  { group: "Gateways", types: GATEWAY_TYPES },
  { group: "Data and notes", types: ARTEFACT_TYPES },
];

export const BPMN_TYPES: readonly StepType[] = BPMN_TYPE_GROUPS.flatMap((g) => g.types);

export interface Size {
  width: number;
  height: number;
}

const sizes = (types: readonly DrawnType[], width: number, height: number): Record<string, Size> =>
  Object.fromEntries(types.map((type) => [type, { width, height }]));

/** The size a boundary event is drawn at: small enough to sit on an activity's edge without covering it. */
export const BOUNDARY_SIZE: Size = { width: 24, height: 24 };
/** Space kept between a boundary event and the corner of its edge or the next shape. */
export const BOUNDARY_CLEARANCE = 4;
/** How far in from a corner an event on the top edge of an activity stays, so it does not cover the activity's sign. */
export const SIGN_CLEARANCE = 20;
/** The activities drawn with a marker (the plus of a sub-process) at the middle of the bottom edge. */
export const BOTTOM_MARKED: readonly DrawnType[] = ["sub_process", "call_activity", "transaction", "adhoc_sub_process"];

/** The size an element of a type is drawn at. */
export const BPMN_SIZES: Record<DrawnType, Size> = {
  ...sizes(DRAWN_ACTIVITIES, 120, 80),
  ...sizes(EVENT_TYPES, 36, 36),
  ...sizes(GATEWAY_TYPES, 50, 50),
  data_object: { width: 36, height: 50 },
  annotation: { width: 140, height: 50 },
} as Record<DrawnType, Size>;

/**
 * @param samePool Whether both ends are in one pool.
 * @returns Why BPMN notation does not allow this connection, or `null` when it does.
 */
export function linkProblem(
  kind: FlowKind, source: BpmnEndType, target: BpmnEndType, label = "", samePool = true,
): string | null {
  const ends = [source, target];
  const artefact = ends.includes("annotation") || ends.includes("data_object");
  const activity = ends.some((end) => isDrawnActivity(end as DrawnType));
  if (kind === "sequence") {
    if (artefact) return "An annotation or data object is joined with an association, not a sequence connection.";
    if (ends.includes("pool") || !samePool) return "A sequence connection cannot leave its pool.";
    return null;
  }
  if (kind === "message") {
    if (samePool) return "A message connection joins two different pools.";
    if (artefact || ends.some((end) => GATEWAY_TYPES.includes(end as StepType))) {
      return "A message connection joins activities, events and pools.";
    }
    if (source === "start_event" || target === "end_event") {
      return "A start event sends no message and an end event receives none.";
    }
    return null;
  }
  if (kind === "failure") {
    if (!isDrawnActivity(source as DrawnType)) return "A failure path starts at a task or sub-process.";
    if (["annotation", "data_object", "start_event"].includes(target)) {
      return "A failure path cannot lead to a start event, an annotation or a data object.";
    }
    if (ends.includes("pool") || !samePool) return "A failure path cannot leave its pool.";
    return null;
  }
  if (label) return "BPMN gives an association no label.";
  if (ends.includes("annotation")) return null;
  if (ends.includes("data_object") && activity) return null;
  return "An association joins an annotation to a step, or a data object to a task or sub-process.";
}

/** What an element is called in lists and messages: its name, else its type's. */
export const stepTitle = (name: string, type: StepType): string => name || STEP_TYPE_LABEL[type];

/** What an element that is not a step is called: its name, else its element's kind in words. */
export function otherTitle(tag: string, name: string): string {
  if (name) return name;
  const words = tag.replace(/(?<!^)(?=[A-Z])/g, " ").toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}
