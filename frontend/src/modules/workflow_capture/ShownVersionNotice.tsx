/**
 * Module: modules/workflow_capture/ShownVersionNotice
 *
 * The notice a workflow page draws while it shows a kept version instead of the current content: the version is
 * read-only, what is known of it (the event, who, when and its note) and Return to current as the one way back.
 *
 * Design decisions: the notice is the page's one statement that what is shown cannot be changed, so no tab explains it
 * again; restoring the version is a row of the page's actions menu, not a second button here.
 */
import { VERSION_EVENT_LABEL, type WorkflowVersion } from "./types";

/**
 * @param version The kept version the page shows.
 * @param revisionPending Whether a revision of the approved workflow is being written, so the current content is the draft revision.
 * @param onReturn Shows the current content again.
 */
export function ShownVersionNotice({
  version, revisionPending, onReturn,
}: { version: WorkflowVersion; revisionPending: boolean; onReturn: () => void }) {
  const kind = version.is_served ? "the approved version in use" : "a kept version";
  const known = `${VERSION_EVENT_LABEL[version.event]} by ${version.created_by.label}, ${new Date(version.created_at).toLocaleDateString()}`;
  return (
    <div className="card row" role="note" aria-label="Version shown" style={{ alignItems: "center", gap: "var(--space-3)" }}>
      <span className="stack" style={{ flex: 1, minWidth: 0, gap: "var(--space-1)" }}>
        <span>
          {`Version ${version.version_no} is ${kind} and is read-only.`}
          {revisionPending ? " The revision being written is the current content." : ""}
        </span>
        <span className="text-muted">{version.comment ? `${known}. ${version.comment}` : known}</span>
      </span>
      <button type="button" className="btn btn-sm" style={{ flex: "none" }} onClick={onReturn}>Return to current</button>
    </div>
  );
}
