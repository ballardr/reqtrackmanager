/**
 * Module: modules/traceability/DefinitionPreviewDialog
 *
 * The confirmation shown before the control of project policy is saved, when saving would change something in a project:
 * the policies that stop or start applying, the parts that are switched on and the access that follows.
 *
 * Responsibilities: draw the server's preview and report the person's choice. It never saves.
 *
 * Dependencies: `Modal`, `FormActions`, `ProjectChangeList`, `changeLines`.
 */
import { FormActions } from "../../components/FormActions";
import { Modal } from "../../components/Modal";
import { definitionChanges } from "./changeLines";
import type { DefinitionPreview } from "./definitionApi";
import { ProjectChangeList } from "./ProjectChangeList";

/**
 * @param preview What saving would change.
 * @param onConfirm Saves the control.
 * @param onCancel Keeps the draft and saves nothing.
 */
export function DefinitionPreviewDialog({
  preview, onConfirm, onCancel,
}: { preview: DefinitionPreview; onConfirm: () => void; onCancel: () => void }) {
  const projects = definitionChanges(preview);
  return (
    <Modal title="What this change does" onClose={onCancel}>
      <div className="stack">
        <FormActions onCancel={onCancel} onSave={onConfirm} saveLabel="Save change" />
        <p style={{ margin: 0 }}>
          Saving changes {projects.length === 1 ? "1 project" : `${projects.length} projects`}. A policy that stops applying
          is kept, and any control it added stops with it.
        </p>
        <ProjectChangeList ariaLabel="Affected projects" projects={projects} />
      </div>
    </Modal>
  );
}
