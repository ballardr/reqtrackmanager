/**
 * Module: modules/workflow_capture/workflowSort
 *
 * The values a workflow list sorts by, and the text of its "derived from" cell, shared by both lists so a sort orders
 * what the cells show.
 */
import { TIME_SORT_KEYS } from "../../hooks/useListSort";
import { TIME_SORT_VALUES } from "../../utils/sortRows";
import { PERSPECTIVE_LABEL, WORKFLOW_STATUS_LABEL, type Workflow } from "./types";

export const WORKFLOW_SORT_KEYS = [
  "unique_code", "title", "perspective", "status", "owner", "steps", "diagrams", "derived_from", ...TIME_SORT_KEYS,
] as const;

/** The text of a "derived from" cell: the source's code and title, or that it cannot be opened. */
export function sourceText(workflow: Workflow): string | null {
  const source = workflow.derived_from;
  if (!source) return null;
  return source.locked ? "Not available to you" : `${source.unique_code} ${source.title}`;
}

export const workflowSortValues = {
  ...TIME_SORT_VALUES,
  unique_code: (w: Workflow) => w.unique_code,
  title: (w: Workflow) => w.title,
  perspective: (w: Workflow) => PERSPECTIVE_LABEL[w.perspective],
  status: (w: Workflow) => WORKFLOW_STATUS_LABEL[w.status],
  owner: (w: Workflow) => w.owner?.label ?? null,
  steps: (w: Workflow) => w.step_count,
  diagrams: (w: Workflow) => w.diagram_count,
  derived_from: sourceText,
};
