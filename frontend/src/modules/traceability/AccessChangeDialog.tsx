/**
 * Module: modules/traceability/AccessChangeDialog
 *
 * The confirmation shown before a change that would grant or withdraw project access through required groups: each
 * affected project with the groups it gains and the roles each group gains, loses or keeps.
 *
 * Responsibilities: draw the changes and report the person's choice. It never makes the change.
 *
 * Design decisions: the list is the whole of what the server's preview returned, so nobody confirms a change to access
 * they have not been shown; the dialog scrolls rather than truncating it.
 *
 * Dependencies: `Modal`, `FormActions`, `ProjectChangeList`, `changeLines`.
 */
import { FormActions } from "../../components/FormActions";
import { Modal } from "../../components/Modal";
import { accessLines } from "./changeLines";
import { ProjectChangeList } from "./ProjectChangeList";
import type { ProjectAccessChange } from "./types";

/**
 * @param changes The projects whose access would change.
 * @param onConfirm Makes the change.
 * @param onCancel Leaves everything as it is.
 */
export function AccessChangeDialog({
  changes, onConfirm, onCancel,
}: { changes: ProjectAccessChange[]; onConfirm: () => void; onCancel: () => void }) {
  return (
    <Modal title="Project access changes" onClose={onCancel}>
      <div className="stack">
        <FormActions onCancel={onCancel} onSave={onConfirm} saveLabel="Apply change" />
        <p style={{ margin: 0 }}>
          This change alters who has access in {changes.length === 1 ? "1 project" : `${changes.length} projects`}.
        </p>
        <ProjectChangeList
          ariaLabel="Affected projects"
          projects={changes.map((change) => ({ id: change.project_id, name: change.project_name, lines: accessLines(change) }))}
        />
      </div>
    </Modal>
  );
}
