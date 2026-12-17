/**
 * Module: modules/workflow_capture/CopyWorkflowDialog
 *
 * Copying a workflow: the dialog the workflow page's "Copy workflow" row opens.
 *
 * Responsibilities:
 * - Take the copy's title (empty means the source's title followed by "(copy)") and, where the source has a draft
 *   revision, which content to copy.
 * - Offer "Replaces this workflow", unchecked, for a project workflow, so the copy supersedes the source when approved.
 * - Say what is copied and what is not before the copy is made.
 *
 * Design decisions: nothing is written until Copy is pressed, and no link of the source is copied, so a copy starts with no
 * Pain Point, Risk or other link; the Related records panel offers those on request. The replacement choice is a
 * checkbox so a copy kept as a variant is the default.
 *
 * External dependencies: the module's API, `Modal`, `FormActions`, `TextField`, `LabeledSelect`, `CheckboxField`.
 */
import { useState } from "react";

import { FormActions } from "../../components/FormActions";
import { CheckboxField, TextField } from "../../components/FormFields";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Modal } from "../../components/Modal";
import { toErrorMessage } from "../../context/ToastContext";
import type { WorkflowApi, WorkflowScope } from "./api";
import { WORKFLOW_HELP } from "./help";
import { NAME_MAX, PUBLISH_SOURCE_LABEL, type PublishSource, type WorkflowDetail } from "./types";
import { useWorkflowCode } from "./useWorkflowCode";

/**
 * @param client The module's API.
 * @param scope The project or organisation the copy is created in.
 * @param source The workflow to copy; `has_pending_revision` offers the choice of content.
 * @param canReplace Whether the copy may replace the source (a project workflow of the scope's project).
 * @param onClose Closes the dialog.
 * @param onCopied Takes the workflow created.
 */
export function CopyWorkflowDialog({
  client, scope, source, canReplace, onClose, onCopied,
}: {
  client: WorkflowApi;
  scope: WorkflowScope;
  source: Pick<WorkflowDetail, "id" | "unique_code" | "title" | "organization_id" | "has_pending_revision">;
  canReplace: boolean;
  onClose: () => void;
  onCopied: (copy: WorkflowDetail) => void;
}) {
  const code = useWorkflowCode(source.organization_id);
  const [title, setTitle] = useState("");
  const [content, setContent] = useState<PublishSource>("approved");
  const [replaces, setReplaces] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function copy() {
    setBusy(true);
    setError(null);
    try {
      onCopied(await client.copy(scope, {
        source_workflow_id: source.id,
        ...(title.trim() ? { title: title.trim() } : {}),
        ...(source.has_pending_revision ? { source: content } : {}),
        replaces: canReplace && replaces,
      }));
    } catch (err) {
      setError(toErrorMessage(err, "The workflow could not be copied."));
      setBusy(false);
    }
  }

  return (
    <Modal title={`Copy ${code(source.unique_code)}`} size="lg" onClose={onClose}>
      <div className="stack">
        <FormActions error={error} onCancel={onClose} saveLabel="Copy" saveDisabled={busy} onSave={() => void copy()} />
        <TextField
          label="Title" help={WORKFLOW_HELP.copyTitle} value={title} onChange={setTitle} placeholder={`${source.title} (copy)`}
          inputProps={{ maxLength: NAME_MAX }}
        />
        {source.has_pending_revision && (
          <LabeledSelect
            label="Content" help={WORKFLOW_HELP.copySource} placeholder={null} value={content}
            onChange={(value) => setContent(value as PublishSource)}
            options={(["approved", "draft"] as const).map((value) => ({ value, label: PUBLISH_SOURCE_LABEL[value] }))}
          />
        )}
        {canReplace && (
          <CheckboxField label="Replaces this workflow" help={WORKFLOW_HELP.copyReplaces} checked={replaces} onChange={setReplaces} />
        )}
        <p style={{ margin: 0 }}>
          The copy is a draft owned by you. It copies the steps, lanes, areas, stages and pictures once. Links, comments, tags and
          places are not copied, and the two workflows are changed separately.
        </p>
      </div>
    </Modal>
  );
}
