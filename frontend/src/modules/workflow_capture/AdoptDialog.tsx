/**
 * Module: modules/workflow_capture/AdoptDialog
 *
 * Adopting a proposal as the current workflow: a preview of what it replaces, the optional archiving of the workflow it
 * was derived from, and the adoption.
 *
 * Responsibilities:
 * - Say what adopting does and what stops it (a proposal calling a proposed workflow, a previous workflow still called).
 * - Offer to archive the previous workflow only where the server says it can be, never ticked by default.
 * - Quote the proposal's version, so a change in between is refused instead of adopted unseen.
 *
 * Design decisions: the previous workflow is left as it is unless the box is ticked; a refusal reloads the preview.
 *
 * External dependencies: the module's API, `Modal`, `FormActions`, `CheckboxField`, `TextField`.
 */
import { useEffect, useState } from "react";

import { CheckboxField, TextField } from "../../components/FormFields";
import { FormActions } from "../../components/FormActions";
import { InlineMessage } from "../../components/InlineMessage";
import { Modal } from "../../components/Modal";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage } from "../../context/ToastContext";
import type { WorkflowApi, WorkflowScope } from "./api";
import { WORKFLOW_HELP } from "./help";
import { WORKFLOW_STATUS_LABEL, type AdoptPreview, type WorkflowDetail } from "./types";
import { useOwnedCodes, useWorkflowCode } from "./useWorkflowCode";

/**
 * @param client The module's API.
 * @param scope The project or organisation the proposal belongs to.
 * @param workflow The proposal to adopt.
 * @param onClose Closes the dialog.
 * @param onAdopted Takes the workflow after it was adopted.
 */
export function AdoptDialog({
  client, scope, workflow, onClose, onAdopted,
}: {
  client: WorkflowApi;
  scope: WorkflowScope;
  workflow: Pick<WorkflowDetail, "id" | "unique_code" | "organization_id">;
  onClose: () => void;
  onAdopted: (adopted: WorkflowDetail) => void;
}) {
  const [preview, setPreview] = useState<AdoptPreview | null>(null);
  const [archive, setArchive] = useState(false);
  const [comment, setComment] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const code = useWorkflowCode(workflow.organization_id);
  const codeOf = useOwnedCodes([...(preview?.previous ? [preview.previous] : []), ...(preview?.proposed_calls ?? [])]);

  useEffect(() => {
    let live = true;
    client.adoptPreview(scope, workflow.id)
      .then((found) => {
        if (live) setPreview(found);
      })
      .catch((err) => {
        if (live) setError(toErrorMessage(err, "The adoption preview could not be loaded."));
      });
    return () => { live = false; };
  }, [client, scope, workflow.id, refresh]);

  const blocked = (preview?.proposed_calls.length ?? 0) > 0;
  const previous = preview?.previous ?? null;
  const callers = preview?.archive_blocked_by?.callers ?? [];

  async function adopt() {
    if (!preview) return;
    setBusy(true);
    setError(null);
    try {
      onAdopted(await client.adopt(scope, workflow.id, {
        row_version: preview.row_version, archive_previous: archive && preview.can_archive_previous, comment: comment.trim(),
      }));
    } catch (err) {
      setError(toErrorMessage(err, "The proposal could not be adopted."));
      setBusy(false);
      // A refusal may mean the preview is out of date.
      setRefresh((n) => n + 1);
    }
  }

  return (
    <Modal title={`Adopt ${code(workflow.unique_code)} as the current workflow`} size="lg" onClose={onClose}>
      <div className="stack">
        <FormActions
          error={error} onCancel={onClose} saveLabel="Adopt" saveDisabled={preview === null || busy || blocked}
          onSave={() => void adopt()}
        />
        {preview === null && !error && <Spinner />}
        {preview && (
          <>
            <p style={{ margin: 0 }}>
              The proposal becomes the current workflow and the time of adoption is recorded. Its content, links and
              comments are not changed.
            </p>
            {blocked && (
              <InlineMessage tone="warning">
                {`A current workflow cannot call a proposed one. Adopt or change these first: ${preview.proposed_calls.map((item) => `${codeOf(item)} ${item.title ?? ""}`.trim()).join(", ")}.`}
              </InlineMessage>
            )}
            {previous && !previous.locked && (
              <p style={{ margin: 0, overflowWrap: "anywhere" }}>
                {`Derived from ${codeOf(previous)} ${previous.title}${preview.previous_status ? ` (${WORKFLOW_STATUS_LABEL[preview.previous_status].toLowerCase()})` : ""}. It stays as it is unless you archive it below.`}
              </p>
            )}
            {preview.can_archive_previous && (
              <CheckboxField
                label={`Archive ${previous ? codeOf(previous) : "the workflow it was derived from"} with this change`} help={WORKFLOW_HELP.adoptArchive} checked={archive}
                onChange={setArchive} disabled={callers.length > 0}
              />
            )}
            {callers.length > 0 && (
              <InlineMessage tone="warning">
                {`${previous ? codeOf(previous) : "The workflow it was derived from"} cannot be archived while steps call it: ${callers.map((c) => `${c.step_code} ${c.step_name}`).join(", ")}${(preview.archive_blocked_by?.hidden ?? 0) > 0 ? ` and ${preview.archive_blocked_by?.hidden} you cannot open` : ""}.`}
              </InlineMessage>
            )}
            <TextField label="Comment" help={WORKFLOW_HELP.adoptComment} value={comment} onChange={setComment} />
          </>
        )}
      </div>
    </Modal>
  );
}
