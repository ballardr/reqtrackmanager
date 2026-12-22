/**
 * Module: hooks/useApprovalWithParts
 *
 * Approving a record that is made of parts asks once: reads the parts the approval would move (`api/lifecycleParts`) and,
 * when there are any, opens `ApproveWithPartsDialog`; a record with no part left to approve is approved at once, with no
 * dialog and no extra step for the person.
 *
 * Responsibilities:
 * - `request()` is called by the page when the person chooses the approving move; it reads the parts, then either approves
 *   or opens the dialog.
 * - The page's `approve(cascade)` makes the status move and resolves to the server's refusal text (or null); the hook shows
 *   a refusal in the dialog, or as a toast when no dialog was needed.
 *
 * Design decisions: the hook holds no rule; a failure to read the parts stops the approval with a message rather than
 * approving the record without telling the person its parts were not checked.
 *
 * Dependencies: `api/lifecycleParts`, `ApproveWithPartsDialog`, `ToastContext`.
 */
import { useCallback, useState, type ReactNode } from "react";

import { lifecyclePartsApi, type LifecyclePart, type LifecyclePartsApi } from "../api/lifecycleParts";
import { ApproveWithPartsDialog } from "../components/ApproveWithPartsDialog";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { t } from "../i18n/strings";

const strings = t();

/**
 * @param target The record: its project, registered type, id and singular name.
 * @param approve Makes the approving status move, with the record's parts when `cascade`; resolves to the refusal text or null.
 * @param api Injectable call (stories); the live API by default.
 * @returns `request` to start an approval and `dialog` for the page to draw.
 */
export function useApprovalWithParts(
  target: { projectId: string; artefactType: string; recordId: string; recordLabel: string },
  approve: (cascade: boolean) => Promise<string | null>,
  api: LifecyclePartsApi = lifecyclePartsApi,
): { request: () => Promise<void>; dialog: ReactNode } {
  const { showToast } = useToast();
  const [parts, setParts] = useState<LifecyclePart[] | null>(null);
  const { projectId, artefactType, recordId, recordLabel } = target;

  const request = useCallback(async () => {
    let found: LifecyclePart[];
    try {
      found = await api.get(projectId, artefactType, recordId, "approve");
    } catch (err) {
      showToast(toErrorMessage(err, strings.lifecycleParts.loadFailed), "error");
      return;
    }
    if (found.length > 0) {
      setParts(found);
      return;
    }
    const refusal = await approve(false);
    if (refusal !== null) showToast(refusal, "error");
  }, [api, projectId, artefactType, recordId, approve, showToast]);

  const dialog = parts ? (
    <ApproveWithPartsDialog recordLabel={recordLabel} parts={parts} onApprove={approve} onClose={() => setParts(null)} />
  ) : null;
  return { request, dialog };
}
