/**
 * Module: modules/workflow_capture/connectionPlan
 *
 * Adds a step together with the connections a person asks for, and says beforehand what that will create.
 *
 * Responsibilities:
 * - `defaultComesFrom`: the step a new step follows when the person has chosen none.
 * - `addStepWithConnections`: places the step directly after the step it comes from, makes the connections the order of the
 *   steps cannot make, and reports each requested connection as made by the order, made explicitly or refused.
 * - `isNotConnected` and `stepsWithoutWayIn`: the steps no connection reaches or leaves, for the Not connected marker.
 *
 * Design decisions:
 * - The order of the steps carries the sequence (`outline`): a step placed after another is connected to it, and to the
 *   step that followed, without a stored connection. A stored connection is made only for what the order cannot say: a
 *   branch, a failure path, a message, a loop, or a step that is not next to the one it joins.
 * - Making a stored connection can remove one the order implied (a step with a stored exit has no implied exit), so the
 *   connections are made until every requested one exists, which stops because only connections are ever added.
 * - A step that already has a stored exit keeps it: a new connection from it is a branch.
 * - Pure functions of the content, so the form shows the plan from the same code that carries it out.
 *
 * Dependencies: `contentModel`, `outline`, this module's types.
 */
import { addFlow, addStep, connectionProblem, newId, outlineOrder, siblingsOf, type NewStep } from "./contentModel";
import { OUTSIDE_THE_FLOW } from "./outline";
import { FLOW_REASON_LABEL, type FlowKind, type Step, type WorkflowContent } from "./types";

/** One connection a person asks for between the step being edited and another: into it (`from`) or out of it (`to`). */
export interface WantedConnection {
  key: string;
  direction: "from" | "to";
  /** The step at the other end; empty while the person has not chosen it. */
  stepId: string;
  kind: FlowKind;
  /** Words on the connection, such as a gateway's condition. */
  label: string;
}

/** A new row for a connection in `direction`, with no step chosen. */
export const blankConnection = (direction: WantedConnection["direction"]): WantedConnection => ({
  key: newId(), direction, stepId: "", kind: "sequence", label: "",
});

/** How a requested connection comes about. */
export type PlanHow = "order" | "explicit" | "refused";

/** One line of the plan: a requested connection, or one the order adds that nobody asked for. */
export interface PlanLine {
  key: string;
  how: PlanHow | "also";
  text: string;
}

export interface ConnectionPlan {
  /** The content with the step and its connections. */
  content: WorkflowContent;
  /** The new step. */
  id: string;
  lines: PlanLine[];
  /** Why a requested connection is not made: what BPMN does not allow. */
  problems: string[];
  /** What else the change does: a step that would have no way in. */
  warnings: string[];
}

const flowing = (step: Step): boolean => !OUTSIDE_THE_FLOW.includes(step.step_type);

/** Whether the order gives a step no exit: an event whose role ends the flow. */
const endsTheFlow = (step: Step): boolean => step.step_type === "event" && step.flow_role === "end";

/** The number and name that stand for a step in a sentence. */
const named = (step: Step | undefined): string => (step ? `${step.number} ${step.name}` : "");

/** Whether the content has the connection, stored or, for a sequence or message with no words, implied by the order. */
function has(content: WorkflowContent, source: string, target: string, kind: FlowKind, label: string): boolean {
  if (content.flows.some((f) => f.source_step_id === source && f.target_step_id === target && f.flow_kind === kind)) return true;
  return label === "" && content.implied_flows.some((f) => f.source_step_id === source && f.target_step_id === target && f.flow_kind === kind);
}

/**
 * @param content The edited content.
 * @param selectedId The step the person has selected, if any.
 * @param parent The step whose children the new step joins (`null` for the top level).
 * @returns The selected step, else the last step of the level that is not an event whose role ends the flow, else `null`.
 */
export function defaultComesFrom(content: WorkflowContent, selectedId: string | null, parent: string | null): string | null {
  const selected = selectedId ? content.steps.find((s) => s.id === selectedId) : undefined;
  if (selected && flowing(selected) && !endsTheFlow(selected)) return selected.id;
  const last = siblingsOf(content, parent).filter((s) => flowing(s) && !endsTheFlow(s)).pop();
  return last?.id ?? null;
}

/** The steps that are in the flow, have no connection into them and are not the first of their process. */
export function stepsWithoutWayIn(content: WorkflowContent): Set<string> {
  const reached = new Set<string>();
  for (const f of [...content.flows, ...content.implied_flows]) {
    if (f.flow_kind !== "association") reached.add(f.target_step_id);
  }
  const first = new Set<string>();
  const seen = new Set<string>();
  for (const step of outlineOrder(content)) {
    if (!flowing(step)) continue;
    const process = `${step.parent_step_id ?? ""}|${step.effective_pool_id ?? ""}`;
    if (!seen.has(process)) {
      seen.add(process);
      first.add(step.id);
    }
  }
  return new Set(content.steps.filter((s) => flowing(s) && s.event_look !== "start" && !first.has(s.id) && !reached.has(s.id)).map((s) => s.id));
}

/**
 * Whether a step is in a process of two or more steps and has no connection at all, stored or implied: nothing leads to it
 * and it leads to nothing. A process of one step is connected to its automatic start and end.
 */
export function isNotConnected(content: WorkflowContent, step: Step): boolean {
  if (!flowing(step)) return false;
  const touching = [...content.flows, ...content.implied_flows]
    .some((f) => f.flow_kind !== "association" && (f.source_step_id === step.id || f.target_step_id === step.id));
  if (touching) return false;
  const process = (s: Step) => `${s.parent_step_id ?? ""}|${s.effective_pool_id ?? ""}`;
  return content.steps.filter((s) => flowing(s) && process(s) === process(step)).length >= 2;
}

/**
 * Adds a step and makes the connections asked for.
 *
 * @param content The edited content.
 * @param values The new step; placed directly after the first requested `from` step, else where the values say.
 * @param wanted The connections, each between the new step and another step.
 * @returns The content, the new step's id and the plan: what each connection became, what BPMN refused and what else
 *   changed. A requested connection with no step chosen is left out of the plan.
 */
export function addStepWithConnections(content: WorkflowContent, values: NewStep, wanted: readonly WantedConnection[]): ConnectionPlan {
  const asked = wanted.filter((w) => w.stepId !== "" && content.steps.some((s) => s.id === w.stepId));
  const anchor = asked.find((w) => w.direction === "from" && w.kind === "sequence") ?? asked.find((w) => w.direction === "from");
  const placed = addStep(content, anchor ? { ...values, after_step_id: anchor.stepId } : values);
  const id = placed.id;
  let next = placed.content;
  const ends = (w: WantedConnection): [string, string] => (w.direction === "from" ? [w.stepId, id] : [id, w.stepId]);
  const problems: string[] = [];
  const refused = new Set<string>();
  const sentence = (w: WantedConnection, current: WorkflowContent) => {
    const other = current.steps.find((s) => s.id === w.stepId);
    return `${w.label || FLOW_REASON_LABEL[w.kind]} – ${w.direction === "from" ? "from" : "to"} – ${named(other)}`;
  };

  for (let round = 0; round <= asked.length; round += 1) {
    const missing = asked.filter((w) => !refused.has(w.key) && !has(next, ...ends(w), w.kind, w.label));
    if (missing.length === 0) break;
    for (const w of missing) {
      const [source, target] = ends(w);
      const problem = connectionProblem(next, w.kind, source, target, w.label);
      if (problem) {
        refused.add(w.key);
        problems.push(`${sentence(w, next)}: ${problem}`);
      } else {
        next = addFlow(next, { source, target, kind: w.kind, label: w.label }).content;
      }
    }
  }

  const lines: PlanLine[] = asked.map((w) => {
    const [source, target] = ends(w);
    if (refused.has(w.key)) return { key: w.key, how: "refused", text: sentence(w, next) };
    const stored = next.flows.some((f) => f.source_step_id === source && f.target_step_id === target && f.flow_kind === w.kind);
    return { key: w.key, how: stored ? "explicit" : "order", text: sentence(w, next) };
  });
  // What the order connects that nobody asked for (the step before and the step after).
  for (const f of next.implied_flows) {
    if ((f.source_step_id !== id && f.target_step_id !== id) || asked.some((w) => ends(w)[0] === f.source_step_id && ends(w)[1] === f.target_step_id)) continue;
    const from = f.target_step_id === id;
    const other = next.steps.find((s) => s.id === (from ? f.source_step_id : f.target_step_id));
    lines.push({ key: `also-${f.source_step_id}-${f.target_step_id}`, how: "also", text: `${FLOW_REASON_LABEL[f.flow_kind]} – ${from ? "from" : "to"} – ${named(other)}` });
  }

  const before = stepsWithoutWayIn(content);
  const warnings = [...stepsWithoutWayIn(next)].filter((stepId) => stepId !== id && !before.has(stepId))
    .map((stepId) => `${named(next.steps.find((s) => s.id === stepId))} would have no connection into it.`);
  const made = next.steps.find((s) => s.id === id);
  if (made && isNotConnected(next, made)) warnings.push("The step is not connected: nothing leads to it and it leads to nothing.");
  return { content: next, id, lines, problems, warnings };
}
