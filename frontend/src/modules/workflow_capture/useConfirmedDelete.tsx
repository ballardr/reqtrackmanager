/**
 * Module: modules/workflow_capture/useConfirmedDelete
 *
 * The confirmation of a deletion in a workflow (the workflow, a diagram, a step, a lane or a connection), in the two
 * steps the API has: a deletion the server refuses because steps have links or comments asks again, naming them, before
 * it removes their links.
 *
 * External dependencies: `ConfirmDialog`, `stepsInUse` (the shape of the server's refusal).
 */
import { useState, type ReactNode } from "react";

import { ConfirmDialog } from "../../components/ConfirmDialog";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useWorkflowCode } from "./useWorkflowCode";
import { stepsInUse } from "./stepsInUse";

export interface DeleteRequest {
  title: string;
  message: string;
  confirmLabel: string;
  /** The toast after it succeeds. */
  done: string;
  /** Deletes; `deleteLinks` is true after the person agreed to lose the links of the steps named. */
  run: (deleteLinks: boolean) => Promise<unknown>;
  /** What to do after it succeeds (reload, leave the page). */
  after: () => void;
}

/**
 * @param organizationId The organisation that owns the workflow, or null/undefined for a project's.
 * @returns `ask`, which opens the confirmation, and `dialog`, which the caller renders.
 */
export function useConfirmedDelete(organizationId?: string | null): { ask: (request: DeleteRequest) => void; dialog: ReactNode } {
  const { showToast } = useToast();
  const code = useWorkflowCode(organizationId);
  const [pending, setPending] = useState<{ request: DeleteRequest; steps: string[] | null } | null>(null);

  async function confirm(request: DeleteRequest, deleteLinks: boolean) {
    setPending(null);
    try {
      await request.run(deleteLinks);
    } catch (err) {
      const steps = stepsInUse(err);
      if (steps && !deleteLinks) {
        setPending({ request, steps });
        return;
      }
      showToast(toErrorMessage(err, "It could not be deleted."), "error");
      return;
    }
    showToast(request.done);
    request.after();
  }

  const dialog = pending ? (
    <ConfirmDialog
      title={pending.request.title}
      message={pending.steps
        ? `These steps have links or comments: ${pending.steps.map(code).join(", ")}. Deleting them removes their links.`
        : pending.request.message}
      confirmLabel={pending.steps ? "Delete and remove links" : pending.request.confirmLabel}
      onConfirm={() => void confirm(pending.request, pending.steps !== null)}
      onCancel={() => setPending(null)}
    />
  ) : null;

  return { ask: (request) => setPending({ request, steps: null }), dialog };
}
