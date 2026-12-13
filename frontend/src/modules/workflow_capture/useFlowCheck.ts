/**
 * Module: modules/workflow_capture/useFlowCheck
 *
 * The result of a workflow's flow check as its page holds it, for the Flow check button and the "No longer valid" badge.
 *
 * Design decisions:
 * - A result belongs to the content it was read from: it is dropped when the page reloads or shows other content.
 * - An approved workflow is checked when it is shown, since a stricter rule may refuse what was approved earlier. A draft
 *   is checked on request, or when a submission or approval is refused.
 */
import { useCallback, useEffect, useState } from "react";

import { toErrorMessage, useToast } from "../../context/ToastContext";
import type { WorkflowApi, WorkflowScope } from "./api";
import type { FlowCheck, FlowProblem, WorkflowDetail } from "./types";

function checkOf(problems: FlowProblem[]): FlowCheck {
  const error_count = problems.filter((p) => p.severity === "error").length;
  return { error_count, warning_count: problems.length - error_count, problems };
}

/**
 * @param revision Changes whenever the page reads the workflow again.
 * @returns The result for the content shown (`null` before a check), `run` to check, and `refused` to show what stopped a
 * move.
 */
export function useFlowCheck(
  client: WorkflowApi, scope: WorkflowScope, workflow: WorkflowDetail | null, versionId: string | undefined, revision: number,
) {
  const { showToast } = useToast();
  const id = workflow?.id;
  const key = workflow ? `${workflow.id}:${workflow.row_version}:${workflow.updated_at}:${versionId ?? ""}:${revision}` : "";
  const [held, setHeld] = useState<{ key: string; result: FlowCheck } | null>(null);
  // Only the Approved content is checked on view; a kept version is a copy that is never checked and carries no badge.
  const approved = workflow?.status === "approved" && workflow.shown_version === null;

  const run = useCallback(async () => {
    if (!id) return;
    try {
      setHeld({ key, result: await client.check(scope, id, versionId) });
    } catch (err) {
      showToast(toErrorMessage(err, "The workflow could not be checked."), "error");
    }
  }, [client, scope, id, versionId, key, showToast]);

  useEffect(() => {
    if (!approved || !id) return;
    let live = true;
    // The badge is an addition to the page: a check that cannot be read leaves it off.
    client.check(scope, id, versionId).then((result) => { if (live) setHeld({ key, result }); }).catch(() => undefined);
    return () => { live = false; };
  }, [client, scope, id, versionId, key, approved]);

  const refused = useCallback((problems: FlowProblem[]) => setHeld({ key, result: checkOf(problems) }), [key]);
  return { result: held?.key === key ? held.result : null, run, refused };
}
