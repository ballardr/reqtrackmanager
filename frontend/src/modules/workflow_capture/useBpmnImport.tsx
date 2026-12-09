/**
 * Module: modules/workflow_capture/useBpmnImport
 *
 * The "Import BPMN file" action of a workflow list: its menu row, offered only to someone who may author workflows in the
 * scope, and the dialog the row opens.
 *
 * Responsibilities:
 * - Offer the row for the list's one actions menu, and open `BpmnImportDialog` from it.
 * - Open the imported workflow's page once the import has created it.
 *
 * External dependencies: `BpmnImportDialog`, `useWorkflowCapabilities` (the viewer's rights), the router.
 */
import { useMemo, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";

import type { ActionMenuItem } from "../../components/ActionMenu";
import { useToast } from "../../context/ToastContext";
import { workflowApi, type WorkflowApi, type WorkflowScope } from "./api";
import { BpmnImportDialog } from "./BpmnImportDialog";
import { workflowPathOf } from "./contentEditor";
import { useWorkflowCapabilities } from "./useWorkflowCapabilities";

/**
 * @param scope The project or organisation whose list offers the import.
 * @param client The API to use; defaults to the live one (a story injects its own).
 * @returns `items` for the list's actions menu (empty for a viewer who may not author) and `dialog` to render beside it.
 */
export function useBpmnImport(
  scope: WorkflowScope, client: WorkflowApi = workflowApi,
): { items: ActionMenuItem[]; dialog: ReactNode } {
  const capabilities = useWorkflowCapabilities(client, scope);
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  const { showToast } = useToast();
  const items = useMemo<ActionMenuItem[]>(
    () => (capabilities?.manage_workflows ? [{ label: "Import BPMN file", onSelect: () => setOpen(true) }] : []),
    [capabilities?.manage_workflows],
  );
  const dialog = open ? (
    <BpmnImportDialog
      client={client} scope={scope} onClose={() => setOpen(false)}
      onImported={(workflow) => {
        setOpen(false);
        showToast("Workflow imported as a draft.");
        navigate(workflowPathOf(scope, workflow.id));
      }}
    />
  ) : null;
  return { items, dialog };
}
