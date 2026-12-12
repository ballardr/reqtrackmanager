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
 * - A step that calls a workflow is drawn as a call activity, a step with children as a sub-process and an event as a
 *   start, intermediate or end event, so the drawn types (`DrawnType`) differ from the types a person chooses
 *   (`StepType`): shapes and sizes are keyed by drawn types.
 * - A connection's rules never read an event's look: the look follows the connections, so a rule on it would change the
 *   validity of a stored connection when another one is edited. The server's export keeps the file valid instead.
 */
import type { DrawnType } from "./outline";
import { EVENT_LOOK_LABEL, STEP_TYPE_LABEL, type FlowKind, type StepType } from "./types";

/** What a connection's end is: a drawn type, a pool, or an element that is not a step. */
export type BpmnEndType = DrawnType | "pool" | "other";

/** The step types that are drawn as themselves: every type but the event, which is drawn as one of three. */
export type PlainType = Exclude<StepType, "event">;

export const ACTIVITY_TYPES: readonly PlainType[] = [
  "task", "user_task", "service_task", "manual_task", "script_task", "business_rule_task", "send_task", "receive_task",
  "transaction", "adhoc_sub_process",
];
/** The three ways an event is drawn; none is a stored type. */
export const DRAWN_EVENT_TYPES: readonly DrawnType[] = ["start_event", "intermediate_event", "end_event"];
export const GATEWAY_TYPES: readonly PlainType[] = [
  "exclusive_gateway", "parallel_gateway", "inclusive_gateway", "event_based_gateway", "complex_gateway",
];
export const ARTEFACT_TYPES: readonly PlainType[] = ["data_object", "annotation"];

/** The activities as drawn, with the two a step becomes by calling or having children. */
const DRAWN_ACTIVITIES: readonly DrawnType[] = [...ACTIVITY_TYPES, "call_activity", "sub_process"];
export const isDrawnActivity = (type: DrawnType): boolean => DRAWN_ACTIVITIES.includes(type);

/** The types in the order menus offer them, by group. */
export const BPMN_TYPE_GROUPS: readonly { group: string; types: readonly StepType[] }[] = [
  { group: "Activities", types: ACTIVITY_TYPES },
  { group: "Events", types: ["event"] },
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
  ...sizes(DRAWN_EVENT_TYPES, 36, 36),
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
    if (artefact || ends.some((end) => GATEWAY_TYPES.includes(end as PlainType))) {
      return "A message connection joins activities, events and pools.";
    }
    return null;
  }
  if (kind === "failure") {
    if (!isDrawnActivity(source as DrawnType)) return "A failure path starts at a task or sub-process.";
    if (["annotation", "data_object"].includes(target)) {
      return "A failure path cannot lead to an annotation or a data object.";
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

/** What each drawn event type is called. */
export const DRAWN_EVENT_LABEL: Record<string, string> = {
  start_event: EVENT_LOOK_LABEL.start, intermediate_event: EVENT_LOOK_LABEL.intermediate, end_event: EVENT_LOOK_LABEL.end,
};

/** Whether a drawn type is one of the three an event is drawn as. */
export const isDrawnEvent = (type: DrawnType): boolean => DRAWN_EVENT_TYPES.includes(type);

/** What an element that is not a step is called: its name, else its element's kind in words. */
export function otherTitle(tag: string, name: string): string {
  if (name) return name;
  const words = tag.replace(/(?<!^)(?=[A-Z])/g, " ").toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}
