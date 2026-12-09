/**
 * Module: modules/workflow_capture/ContentSaving
 *
 * The saving controls of the workflow's BPMN and Blueprint views, driven by `useContentSaving`: Save with the status line and the
 * Auto-save switch, the notice that the workflow was changed by someone else, and the question about steps with links or
 * comments that are no longer drawn.
 *
 * Design decisions: Discard changes is offered only with Auto-save off, because with it on there is nothing held back
 * for more than a few seconds.
 *
 * External dependencies: `AutoSaveStatus`, `ConfirmDialog`.
 */
import { useState } from "react";

import { AutoSaveStatus } from "../../components/AutoSaveStatus";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { InlineMessage } from "../../components/InlineMessage";
import { LabeledSelect } from "../../components/LabeledSelect";
import { WORKFLOW_HELP } from "./help";
import type { ContentSaving } from "./useContentSaving";

/** Save, and what applies beside it. `dirty` and `busy` are the editor's. */
export function ContentSaveControls({ saving, dirty, busy }: { saving: ContentSaving; dirty: boolean; busy: boolean }) {
  const [discarding, setDiscarding] = useState(false);
  return (
    <div className="row" style={{ gap: "var(--space-3)", flexWrap: "wrap", alignItems: "center", minWidth: 0 }}>
      <button
        type="button" className="btn btn-sm btn-primary" disabled={!dirty || busy || saving.conflict}
        onClick={() => void saving.save()}
      >
        {busy ? "Saving…" : "Save"}
      </button>
      <AutoSaveStatus
        statusLabel="Save status" status={saving.status} problem={saving.problem}
        autosave={saving.autosave} onAutosave={saving.setAutosave} toggleLabel="Auto-save" help={WORKFLOW_HELP.autosave}
      >
        {!saving.autosave && dirty && (
          <button type="button" className="btn btn-sm" disabled={busy} onClick={() => setDiscarding(true)}>
            Discard changes
          </button>
        )}
      </AutoSaveStatus>
      {discarding && (
        <ConfirmDialog
          title="Discard your changes?"
          message="The workflow goes back to its last saved content."
          confirmLabel="Discard changes"
          onConfirm={() => { setDiscarding(false); saving.discard(); }}
          onCancel={() => setDiscarding(false)}
        />
      )}
    </div>
  );
}

/** @param codeOf A step's code as the viewer sees it. */
export function ContentSaveNotices({
  saving, codeOf, onReload,
}: { saving: ContentSaving; codeOf: (uniqueCode: string) => string; onReload?: () => void }) {
  const [linkedSteps, setLinkedSteps] = useState<"keep" | "delete">("keep");
  return (
    <>
      {saving.conflict && (
        <div className="row" style={{ gap: "var(--space-2)", alignItems: "center", flexWrap: "wrap" }}>
          <InlineMessage tone="warning">
            This workflow was changed by someone else. Reloading shows the latest version and discards your unsaved changes.
          </InlineMessage>
          <button type="button" className="btn btn-sm" onClick={() => { onReload?.(); saving.reload(); }}>
            Reload workflow
          </button>
        </div>
      )}
      {saving.choosing && (
        <ConfirmDialog
          title="Steps with links or comments"
          confirmLabel="Save changes"
          confirmTone={linkedSteps === "delete" ? "danger" : "primary"}
          message={
            <div className="stack">
              <span>
                {`These steps are no longer in the workflow and have links or comments: ${saving.choosing.map(codeOf).join(", ")}.`}
              </span>
              <LabeledSelect
                label="Those steps" help={WORKFLOW_HELP.bpmnLinkedSteps} placeholder={null} value={linkedSteps}
                onChange={(value) => setLinkedSteps(value === "delete" ? "delete" : "keep")}
                options={[{ value: "keep", label: "Keep them" }, { value: "delete", label: "Delete them and their links" }]}
              />
            </div>
          }
          onConfirm={() => { void saving.save(linkedSteps); setLinkedSteps("keep"); }}
          onCancel={() => { saving.closeChoice(); setLinkedSteps("keep"); }}
        />
      )}
    </>
  );
}
