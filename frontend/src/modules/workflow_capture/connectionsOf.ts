/**
 * Module: modules/workflow_capture/connectionsOf
 *
 * The connections of one step, read from a workflow's content: those that reach it and those that leave it, explicit and
 * implied, each with the step at the other end and the reason the connection exists. A pure function of the content, so
 * the hover card, the step's panel and the dialog that changes them agree.
 *
 * Design decisions:
 * - The reason is the connection's own label when it has one (a gateway condition), otherwise the words of its kind
 *   (`FLOW_REASON_LABEL`), so every screen words a connection the same way.
 * - Incoming connections come first: what a step waits for is read before what it starts.
 * - Within a group the connections follow the outline order of the step at the other end, explicit before implied.
 *
 * Dependencies: this module's types.
 */
import { FLOW_REASON_LABEL, type Flow, type FlowKind, type Step, type WorkflowContent } from "./types";

/** One connection as seen from one step. */
export interface StepConnection {
  key: string;
  direction: "outgoing" | "incoming";
  /** The step at the other end, or `null` when the content has no such step. */
  other: Step | null;
  kind: FlowKind;
  label: string;
  /** Why the connection exists: its label, or else the words of its kind. */
  reason: string;
  /** The stored connection, or `null` for one the order of the steps implies. */
  flow: Flow | null;
  sourceId: string;
  targetId: string;
}

/**
 * @param content The workflow's content, with its implied connections.
 * @param stepId The step whose connections are read.
 * @returns The step's connections, those reaching it first, then those leaving it.
 */
export function connectionsOf(content: WorkflowContent, stepId: string): StepConnection[] {
  const index = new Map(content.steps.map((s, i) => [s.id, i]));
  const make = (
    key: string, sourceId: string, targetId: string, kind: FlowKind, label: string, flow: Flow | null,
  ): StepConnection => {
    const otherId = sourceId === stepId ? targetId : sourceId;
    return {
      key, sourceId, targetId, kind, label, flow, reason: label || FLOW_REASON_LABEL[kind],
      direction: sourceId === stepId ? "outgoing" : "incoming",
      other: content.steps.find((s) => s.id === otherId) ?? null,
    };
  };
  const touches = (source: string, target: string) => source === stepId || target === stepId;
  const all = [
    ...content.flows.filter((f) => touches(f.source_step_id, f.target_step_id))
      .map((f) => make(f.id, f.source_step_id, f.target_step_id, f.flow_kind, f.label, f)),
    ...content.implied_flows.filter((f) => touches(f.source_step_id, f.target_step_id))
      .map((f) => make(`${f.source_step_id}:${f.target_step_id}`, f.source_step_id, f.target_step_id, f.flow_kind, "", null)),
  ];
  const rank = (c: StepConnection) => (c.direction === "incoming" ? 0 : 1);
  const place = (c: StepConnection) => index.get(c.other?.id ?? "") ?? Number.MAX_SAFE_INTEGER;
  return all.sort((a, b) => rank(a) - rank(b) || place(a) - place(b));
}

/** @returns The number and name of the step at the other end of a connection, as a screen reader and a menu name it. */
export function otherStepName(c: StepConnection): string {
  return c.other ? `${c.other.number} ${c.other.name}` : "";
}
