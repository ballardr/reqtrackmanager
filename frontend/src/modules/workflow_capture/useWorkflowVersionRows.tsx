/**
 * Module: modules/workflow_capture/useWorkflowVersionRows
 *
 * Which rows of a workflow list have their kept versions open, and the `rowDetails` that draws the panel of an open row.
 *
 * Design decisions: the open rows are the list's own state (several may be open at once); the panel
 * (`WorkflowVersionRows`) reads the versions when it appears, so the list itself needs only `version_count`.
 *
 * External dependencies: `WorkflowVersionRows`, the module's `WorkflowApi`.
 */
import { useState } from "react";
import type { ReactNode } from "react";

import type { WorkflowApi, WorkflowScope } from "./api";
import type { Workflow } from "./types";
import { WorkflowVersionRows } from "./WorkflowVersionRows";

/** What a list's columns need to draw the open and close control of a row. */
export interface WorkflowVersionExpansion {
  isOpen: (workflowId: string) => boolean;
  toggle: (workflowId: string) => void;
}

/**
 * @param client The module's API.
 * @param scopeOf The project or organisation that owns a row (a row of a nested project belongs to its own project).
 * @param hrefOf The address of a workflow's page.
 * @returns The expansion for `workflowColumns` and the `rowDetails` for `DirectoryTable`.
 */
export function useWorkflowVersionRows({
  client, scopeOf, hrefOf,
}: { client: WorkflowApi; scopeOf: (workflow: Workflow) => WorkflowScope; hrefOf: (workflow: Workflow) => string }) {
  const [open, setOpen] = useState<ReadonlySet<string>>(new Set());
  const expansion: WorkflowVersionExpansion = {
    isOpen: (id) => open.has(id),
    toggle: (id) => setOpen((now) => {
      const next = new Set(now);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    }),
  };
  const render = (workflow: Workflow): ReactNode => (
    open.has(workflow.id) && workflow.version_count > 0
      ? <WorkflowVersionRows client={client} scope={scopeOf(workflow)} workflow={workflow} href={hrefOf(workflow)} />
      : null
  );
  return { expansion, rowDetails: { from: "title", render } };
}

