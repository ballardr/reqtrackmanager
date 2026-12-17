/**
 * Module: modules/workflow_capture/workflowSort
 *
 * The values a workflow list sorts by, shared by both lists so a sort orders what the cells show.
 */
import { TIME_SORT_KEYS } from "../../hooks/useListSort";
import { TIME_SORT_VALUES } from "../../utils/sortRows";
import { WORKFLOW_STATUS_LABEL, servedStatus, type Workflow } from "./types";

export const WORKFLOW_SORT_KEYS = [
  "unique_code", "title", "status", "type", "owner", "steps", ...TIME_SORT_KEYS,
] as const;

export const workflowSortValues = {
  ...TIME_SORT_VALUES,
  unique_code: (w: Workflow) => w.unique_code,
  title: (w: Workflow) => w.title,
  status: (w: Workflow) => WORKFLOW_STATUS_LABEL[servedStatus(w)],
  type: (w: Workflow) => w.workflow_type_name,
  owner: (w: Workflow) => w.owner?.label ?? null,
  steps: (w: Workflow) => w.step_count,
};
