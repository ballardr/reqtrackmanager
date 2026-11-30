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
 * Dependencies: `Modal`, `FormActions`.
 */
import { FormActions } from "../../components/FormActions";
import { Modal } from "../../components/Modal";
import type { ProjectAccessChange } from "./types";

const WRAP = { overflowWrap: "anywhere" } as const;

/** @param change One project's changes. @returns One sentence per group created, role granted, withdrawn or kept. */
function lines(change: ProjectAccessChange): string[] {
  return [
    ...change.created_groups.map((name) => `New project group: ${name}`),
    ...change.added.map((role) => `${role.group_name} gains ${role.role_label}`),
    ...change.removed.map((role) => `${role.group_name} loses ${role.role_label}`),
    ...change.kept.map((role) => `${role.group_name} keeps ${role.role_label}, so the project keeps a project manager`),
  ];
}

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
        <ul className="stack" aria-label="Affected projects" style={{ margin: 0, paddingLeft: "1.25rem" }}>
          {changes.map((change) => (
            <li key={change.project_id} data-stress-row style={{ minWidth: 0 }}>
              <strong style={WRAP}>{change.project_name}</strong>
              <ul style={{ margin: 0, paddingLeft: "1.25rem" }}>
                {lines(change).map((line, index) => <li key={index} style={WRAP}>{line}</li>)}
              </ul>
            </li>
          ))}
        </ul>
      </div>
    </Modal>
  );
}
