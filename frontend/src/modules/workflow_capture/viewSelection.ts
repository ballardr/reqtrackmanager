/**
 * Module: modules/workflow_capture/viewSelection
 *
 * What the BPMN and Service blueprint views have selected, and the rules about it that both views and the editor share.
 *
 * Responsibilities: name the kinds of selectable element, find an implied connection by its id, and tell whether a selected
 * element is still in the content, so a view can drop the editor of one that was deleted or undone.
 */
import type { WorkflowContent } from "./types";

/** What a canvas has selected: a step, a pool or lane, a stage, or a connection (explicit or implied). */
export interface ViewSelection {
  kind: "step" | "lane" | "stage" | "flow" | "implied";
  id: string;
}

/**
 * @param content The edited content.
 * @param id An implied-connection id: `implied-<source>-<target>`.
 * @returns The implied connection the id stands for, if the content still implies it.
 */
export const impliedEnds = (content: WorkflowContent, id: string) =>
  content.implied_flows.find((f) => `implied-${f.source_step_id}-${f.target_step_id}` === id);

/**
 * @param content The edited content.
 * @param selection What is selected.
 * @returns True when the element is in the content.
 */
export function selectionExists(content: WorkflowContent, selection: ViewSelection): boolean {
  switch (selection.kind) {
    case "step": return content.steps.some((s) => s.id === selection.id);
    case "lane": return content.lanes.some((l) => l.id === selection.id);
    case "stage": return content.stages.some((s) => s.id === selection.id);
    case "flow": return content.flows.some((f) => f.id === selection.id);
    case "implied": return impliedEnds(content, selection.id) !== undefined;
  }
}
