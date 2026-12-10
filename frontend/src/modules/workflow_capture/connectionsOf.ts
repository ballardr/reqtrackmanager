/**
 * Module: modules/workflow_capture/connectionsOf
 *
 * The connections of one step, read from a workflow's content: those that leave it and those that reach it, explicit and
 * implied, each with the code and name of the step at the other end. A pure function of the content, so the hover card, the
 * step's panel and the dialog that changes them agree.
 *
 * Dependencies: this module's types.
 */
import type { Flow, FlowKind, WorkflowContent } from "./types";

/** One connection as seen from one step. */
export interface StepConnection {
  key: string;
  direction: "outgoing" | "incoming";
  /** The code and name of the step at the other end. */
  other: string;
  kind: FlowKind;
  label: string;
  /** The stored connection, or `null` for one the order of the steps implies. */
  flow: Flow | null;
  sourceId: string;
  targetId: string;
}

/**
 * @param content The workflow's content, with its implied connections.
 * @param stepId The step whose connections are read.
 * @param nameOf The code and name of a step, by id.
 * @returns The step's explicit connections, then its implied ones, each group leaving the step before reaching it.
 */
export function connectionsOf(content: WorkflowContent, stepId: string, nameOf: (id: string) => string): StepConnection[] {
  const make = (
    key: string, sourceId: string, targetId: string, kind: FlowKind, label: string, flow: Flow | null,
  ): StepConnection => ({
    key, sourceId, targetId, kind, label, flow,
    direction: sourceId === stepId ? "outgoing" : "incoming",
    other: nameOf(sourceId === stepId ? targetId : sourceId),
  });
  const touches = (source: string, target: string) => source === stepId || target === stepId;
  const all = [
    ...content.flows.filter((f) => touches(f.source_step_id, f.target_step_id))
      .map((f) => make(f.id, f.source_step_id, f.target_step_id, f.flow_kind, f.label, f)),
    ...content.implied_flows.filter((f) => touches(f.source_step_id, f.target_step_id))
      .map((f) => make(`${f.source_step_id}:${f.target_step_id}`, f.source_step_id, f.target_step_id, f.flow_kind, "", null)),
  ];
  const rank = (c: StepConnection) => (c.direction === "outgoing" ? 0 : 1);
  return all.sort((a, b) => rank(a) - rank(b));
}
