/**
 * Module: modules/workflow_capture/moveEffects
 *
 * What a move of a step changed beyond its own place, read by comparing the content before and after, so the
 * confirmation of a move can say it.
 *
 * Responsibilities:
 * - The moved step's new number.
 * - How many steps now continue from a different pool, lane or stage (a step with none of its own takes the one of the step
 *   above it, so a move changes what the step after the old and the new place continues from).
 * - How many connections the order implies were added or removed (the next step in a sequence follows the order).
 *
 * Design decisions:
 * - Pure and read only from the resolved content, so the same figures are available to a story and a spec.
 * - The flow check runs on the server, so the sentence speaks of connections and places, never of a check result.
 *
 * External dependencies: this module's types.
 */
import type { WorkflowContent } from "./types";

/** What a move changed. */
export interface MoveEffects {
  /** The moved step's number after the move, or an empty text when it is gone. */
  number: string;
  /** Steps whose effective pool, lane or stage changed (the moved step included). */
  placesChanged: number;
  /** Implied connections that were added or removed. */
  impliedChanged: number;
}

const impliedKey = (f: { source_step_id: string; target_step_id: string; flow_kind: string }) =>
  `${f.source_step_id}>${f.target_step_id}:${f.flow_kind}`;

/**
 * @param before The content before the move.
 * @param after The content after the move.
 * @param stepId The step that was moved.
 * @returns What the move changed.
 */
export function moveEffects(before: WorkflowContent, after: WorkflowContent, stepId: string): MoveEffects {
  const was = new Map(before.steps.map((s) => [s.id, `${s.effective_pool_id}|${s.effective_lane_id}|${s.effective_stage_id}`]));
  const placesChanged = after.steps.filter((s) => was.get(s.id) !== `${s.effective_pool_id}|${s.effective_lane_id}|${s.effective_stage_id}`).length;
  const kept = new Set(before.implied_flows.map(impliedKey));
  const now = new Set(after.implied_flows.map(impliedKey));
  const impliedChanged = [...now].filter((k) => !kept.has(k)).length + [...kept].filter((k) => !now.has(k)).length;
  return { number: after.steps.find((s) => s.id === stepId)?.number ?? "", placesChanged, impliedChanged };
}

/**
 * @param name The moved step's name.
 * @param effects What the move changed.
 * @returns The confirmation's text and, when the move changed more than the step's own place, the lines that say so.
 */
export function moveMessage(name: string, effects: MoveEffects): { text: string; details: string[] } {
  const details: string[] = [];
  if (effects.placesChanged > 0) {
    details.push(`${effects.placesChanged} ${effects.placesChanged === 1 ? "step now continues" : "steps now continue"} from a different pool, lane or stage.`);
  }
  if (effects.impliedChanged > 0) {
    details.push(`${effects.impliedChanged} ${effects.impliedChanged === 1 ? "connection" : "connections"} implied by the order ${effects.impliedChanged === 1 ? "was" : "were"} added or removed.`);
  }
  return { text: effects.number ? `Moved ${name} to step ${effects.number}.` : `Moved ${name}.`, details };
}
