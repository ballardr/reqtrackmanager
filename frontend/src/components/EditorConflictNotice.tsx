/**
 * Module: components/EditorConflictNotice
 *
 * The notice an editor shows when the stored record is newer than the one being edited, so the changes were not stored:
 * what happened and one Reload action. Used by every editor that quotes a version (the Architecture diagram editors and
 * the Workflow Capture views), so the wording and the action are the same everywhere.
 */
import { InlineMessage } from "./InlineMessage";

/**
 * @param record What is edited, in lower case ("diagram", "state machine diagram", "workflow").
 * @param onReload Reads the latest version and drops the unsaved changes.
 */
export function EditorConflictNotice({ record, onReload }: { record: string; onReload: () => void }) {
  return (
    <div className="row" style={{ gap: "var(--space-2)", alignItems: "center", flexWrap: "wrap" }}>
      <InlineMessage tone="warning">
        {`This ${record} was changed by someone else. Reloading shows the latest version and discards your unsaved changes.`}
      </InlineMessage>
      <button type="button" className="btn btn-sm" onClick={onReload}>{`Reload ${record}`}</button>
    </div>
  );
}
