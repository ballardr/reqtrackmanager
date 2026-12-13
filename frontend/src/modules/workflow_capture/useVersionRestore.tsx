/**
 * Module: modules/workflow_capture/useVersionRestore
 *
 * Restoring a kept version as the draft: the confirmation, and the choice the server asks for when the restore would
 * remove steps that have links or comments.
 *
 * Responsibilities:
 * - Ask before a restore and say that the content as it stands is kept as a version first.
 * - Where the server names steps in use, ask whether to keep them or delete them with their links, then repeat the
 *   restore with the answer.
 * - Report the outcome as a toast and tell the page to read the workflow again.
 *
 * External dependencies: `RestoreVersionDialog`, the module's API.
 */
import { useState, type ReactNode } from "react";

import { toErrorMessage, useToast } from "../../context/ToastContext";
import type { WorkflowApi, WorkflowScope } from "./api";
import { RestoreVersionDialog, type RestorableVersion } from "./RestoreVersionDialog";
import { stepsInUse } from "./stepsInUse";
import { useWorkflowCode } from "./useWorkflowCode";

/**
 * @param client The module's API.
 * @param scope The owning project or organisation.
 * @param workflowId The workflow.
 * @param rowVersion The workflow version a restore is based on.
 * @param onRestored Called once a restore has finished, whether it succeeded or not, so the page reads the workflow again.
 * @returns `ask` to start a restore of a version, and the `dialog` to render.
 */
export function useVersionRestore({
  client, scope, workflowId, rowVersion, onRestored,
}: {
  client: WorkflowApi; scope: WorkflowScope; workflowId: string; rowVersion: number; onRestored: () => void;
}): { ask: (version: RestorableVersion) => void; dialog: ReactNode } {
  const { showToast } = useToast();
  const [restoring, setRestoring] = useState<{ version: RestorableVersion; steps: string[] | null } | null>(null);
  const code = useWorkflowCode(scope.kind === "org" ? scope.organizationId : null);

  async function restore(version: RestorableVersion, linkedSteps?: "keep" | "delete") {
    setRestoring(null);
    try {
      await client.restoreVersion(scope, workflowId, version.id, rowVersion, linkedSteps);
      showToast(`Version ${version.version_no} restored as the draft.`);
    } catch (err) {
      const steps = stepsInUse(err);
      if (steps && !linkedSteps) {
        setRestoring({ version, steps });
        return;
      }
      showToast(toErrorMessage(err, "The version could not be restored."), "error");
    }
    onRestored();
  }

  return {
    ask: (version) => setRestoring({ version, steps: null }),
    dialog: restoring && (
      <RestoreVersionDialog
        version={restoring.version}
        steps={restoring.steps?.map(code) ?? null}
        onConfirm={(linkedSteps) => void restore(restoring.version, linkedSteps)}
        onCancel={() => setRestoring(null)}
      />
    ),
  };
}
