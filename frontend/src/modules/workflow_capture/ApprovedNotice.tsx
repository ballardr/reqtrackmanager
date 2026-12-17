/**
 * Module: modules/workflow_capture/ApprovedNotice
 *
 * The line a workflow page draws while the workflow is Approved: it is read-only, and Start revision is the one way to
 * change it. A viewer who may not change the workflow sees the sentence without the action.
 *
 * Design decisions: the notice is the page's one action for an Approved workflow, so no field carries its own
 * explanation; the server refuses every change to an Approved workflow as well (`WorkflowLocked`).
 */

/**
 * @param onStartRevision Starts the revision; omit for a viewer who may not change the workflow.
 */
export function ApprovedNotice({ onStartRevision }: { onStartRevision?: () => void }) {
  return (
    <div className="card row" role="note" aria-label="Approved workflow" style={{ alignItems: "center", gap: "var(--space-3)" }}>
      <span style={{ flex: 1, minWidth: 0 }}>
        This workflow is approved and read-only. Start a revision to change it; the approved version stays in use until
        the revision is approved.
      </span>
      {onStartRevision && (
        <button type="button" className="btn btn-sm" style={{ flex: "none" }} onClick={onStartRevision}>Start revision</button>
      )}
    </div>
  );
}
