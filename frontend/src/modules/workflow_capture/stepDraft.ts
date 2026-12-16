/**
 * Module: modules/workflow_capture/stepDraft
 *
 * The values a step form holds and the means to make the pools, lanes and stages a typed name stands for.
 *
 * Responsibilities:
 * - `StepDraft`, `BLANK_STEP` and `draftOf`: the form values of a new step and of a step of the edited content.
 * - `placeMaker`: makes a pool, lane or stage in the edited content as one undo step each.
 *
 * External dependencies: `contentModel`, `useWorkflowEditor` (type only).
 */
import { addLane, addStage } from "./contentModel";
import type { CallRef, EventTrigger, FlowRole, Step, StepType } from "./types";
import type { WorkflowEditor } from "./useWorkflowEditor";

/** The values a step form holds. */
export interface StepDraft {
  name: string;
  step_type: StepType;
  /** For an event only; any other type holds `automatic`. */
  flow_role: FlowRole;
  /** For an event only; any other type holds `none` and empty words. */
  trigger: EventTrigger;
  trigger_detail: string;
  description: string;
  /** A pool or lane; null continues the step above's. */
  lane_id: string | null;
  stage_id: string | null;
  call: CallRef | null;
}

export const BLANK_STEP: StepDraft = { name: "", step_type: "task", flow_role: "automatic", trigger: "none", trigger_detail: "", description: "", lane_id: null, stage_id: null, call: null };

/** The draft a step of the content is edited through. */
export const draftOf = (step: Step): StepDraft => ({
  name: step.name, step_type: step.step_type, flow_role: step.flow_role, trigger: step.trigger, trigger_detail: step.trigger_detail,
  description: step.description, lane_id: step.lane_id,
  stage_id: step.stage_id, call: step.call,
});

/** Makes pools, lanes and stages in the edited content for a name typed in a field; each returns the new record's id. */
export interface PlaceMaker {
  pool: (name: string) => string;
  lane: (name: string, poolId: string | null) => string;
  stage: (name: string) => string;
}

/** The place maker of an editor: it changes the content as one undo step each. */
export function placeMaker(editor: Pick<WorkflowEditor, "edit">): PlaceMaker {
  return {
    pool: (name) => {
      let id = "";
      editor.edit((c) => { const made = addLane(c, { name, kind: "pool" }); id = made.id; return made.content; });
      return id;
    },
    lane: (name, poolId) => {
      let id = "";
      editor.edit((c) => { const made = addLane(c, { name, kind: "lane", pool_id: poolId }); id = made.id; return made.content; });
      return id;
    },
    stage: (name) => {
      let id = "";
      editor.edit((c) => { const made = addStage(c, name); id = made.id; return made.content; });
      return id;
    },
  };
}
