/**
 * Module: modules/workflow_capture/DeriveProposalDialog
 *
 * Starting a proposal from a workflow: the dialog the workflow page's "Derive proposal" row opens.
 *
 * Responsibilities:
 * - Take the proposal's title (empty means the source's title followed by "(proposed)") and, where the source has a
 *   draft revision, which content to copy.
 * - Say what is copied and what is not before the copy is made.
 *
 * Design decisions: nothing is written until Derive is pressed, and no link of the source is copied, so a proposal
 * starts with no Pain Point, Risk or other link; the related-records panel offers those on request.
 *
 * External dependencies: the module's API, `Modal`, `FormActions`, `TextField`, `LabeledSelect`.
 */
import { useState } from "react";

import { FormActions } from "../../components/FormActions";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Modal } from "../../components/Modal";
import { TextField } from "../../components/FormFields";
import { toErrorMessage } from "../../context/ToastContext";
import type { WorkflowApi, WorkflowScope } from "./api";
import { WORKFLOW_HELP } from "./help";
import { NAME_MAX, PUBLISH_SOURCE_LABEL, type PublishSource, type WorkflowDetail } from "./types";
import { useWorkflowCode } from "./useWorkflowCode";

/**
 * @param client The module's API.
 * @param scope The project or organisation the proposal is created in.
 * @param source The workflow to copy; `has_pending_revision` offers the choice of content.
 * @param onClose Closes the dialog.
 * @param onDerived Takes the proposal created.
 */
export function DeriveProposalDialog({
  client, scope, source, onClose, onDerived,
}: {
  client: WorkflowApi;
  scope: WorkflowScope;
  source: Pick<WorkflowDetail, "id" | "unique_code" | "title" | "organization_id" | "has_pending_revision">;
  onClose: () => void;
  onDerived: (proposal: WorkflowDetail) => void;
}) {
  const code = useWorkflowCode(source.organization_id);
  const [title, setTitle] = useState("");
  const [content, setContent] = useState<PublishSource>("approved");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function derive() {
    setBusy(true);
    setError(null);
    try {
      onDerived(await client.derive(scope, {
        source_workflow_id: source.id,
        ...(title.trim() ? { title: title.trim() } : {}),
        ...(source.has_pending_revision ? { source: content } : {}),
      }));
    } catch (err) {
      setError(toErrorMessage(err, "The proposal could not be created."));
      setBusy(false);
    }
  }

  return (
    <Modal title={`Derive a proposal from ${code(source.unique_code)}`} size="lg" onClose={onClose}>
      <div className="stack">
        <FormActions
          error={error} onCancel={onClose} saveLabel="Derive" saveDisabled={busy} onSave={() => void derive()}
        />
        <TextField
          label="Title" help={WORKFLOW_HELP.deriveTitle} value={title} onChange={setTitle} placeholder={`${source.title} (proposed)`}
          inputProps={{ maxLength: NAME_MAX }}
        />
        {source.has_pending_revision && (
          <LabeledSelect
            label="Content" help={WORKFLOW_HELP.deriveSource} placeholder={null} value={content}
            onChange={(value) => setContent(value as PublishSource)}
            options={(["approved", "draft"] as const).map((value) => ({ value, label: PUBLISH_SOURCE_LABEL[value] }))}
          />
        )}
        <p style={{ margin: 0 }}>
          The proposal is a draft with the perspective Proposed, owned by you. It copies the steps, lanes, areas, stages and
          pictures once. Links, comments, tags and places are not copied, and the two workflows are changed separately.
        </p>
      </div>
    </Modal>
  );
}
