/**
 * Module: modules/workflow_capture/BpmnImportDialog
 *
 * The dialog that creates a new draft workflow from a BPMN 2.0 file made in another tool: choose a file, read what the
 * import would create and leave out, then import.
 *
 * Responsibilities:
 * - Read the chosen file as text (at most 1 MB) and ask the server for a preview, which creates nothing.
 * - List what would be created (pools, lanes, steps, connections, implied connections) and what the model has no field
 *   for, by kind and count, and say when the file's positions are discarded.
 * - Import, then hand the new workflow to the caller.
 *
 * Design decisions:
 * - The file is read and validated on the server; the browser only reads its text. Nothing is created until Import.
 *
 * External dependencies: the module's API.
 */
import { useState } from "react";

import { FormActions } from "../../components/FormActions";
import { FileField, TextField } from "../../components/FormFields";
import { InlineMessage } from "../../components/InlineMessage";
import { Modal } from "../../components/Modal";
import { toErrorMessage } from "../../context/ToastContext";
import type { WorkflowApi, WorkflowScope } from "./api";
import { WORKFLOW_HELP } from "./help";
import { NAME_MAX, type BpmnImportPreview, type WorkflowDetail } from "./types";

/** The largest file the import reads. */
const MAX_BYTES = 1_000_000;

const plural = (count: number, word: string) => `${count} ${word}${count === 1 ? "" : "s"}`;

/**
 * @param client The module's API.
 * @param scope The project or organisation the workflow is created in.
 * @param onImported Called with the new workflow.
 * @param onClose Closes the dialog.
 */
export function BpmnImportDialog({
  client, scope, onImported, onClose,
}: {
  client: WorkflowApi;
  scope: WorkflowScope;
  onImported: (workflow: WorkflowDetail) => void;
  onClose: () => void;
}) {
  const [xml, setXml] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const [preview, setPreview] = useState<BpmnImportPreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function choose(file: File | null) {
    setPreview(null);
    setXml(null);
    setError(null);
    if (!file) return;
    if (file.size > MAX_BYTES) {
      setError("The file is larger than 1 MB.");
      return;
    }
    try {
      const text = await file.text();
      const read = await client.previewBpmnImport(scope, text, title.trim() || undefined);
      setXml(text);
      setPreview(read);
      if (!title.trim()) setTitle(Array.from(read.title).slice(0, NAME_MAX).join(""));
    } catch (err) {
      setError(toErrorMessage(err, "The file could not be read."));
    }
  }

  async function send() {
    if (!xml) return;
    setBusy(true);
    setError(null);
    try {
      onImported(await client.importBpmn(scope, xml, title.trim()));
    } catch (err) {
      setError(toErrorMessage(err, "The file could not be imported."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title="Import BPMN file" onClose={onClose}>
      <div className="stack">
        <FileField label="File" required accept=".bpmn,.xml" help={WORKFLOW_HELP.bpmnImportFile} onChange={(file) => void choose(file)} />
        <TextField
          helpNotNeeded required label="Title" ariaLabel="Workflow title" value={title} onChange={setTitle}
          inputProps={{ maxLength: NAME_MAX }}
        />
        {preview && (
          <div className="stack" aria-label="What the import creates">
            <p style={{ margin: 0 }}>
              {`A new draft workflow is created with ${plural(preview.steps, "step")}, ${plural(preview.pools, "pool")}, ${plural(preview.lanes, "lane")} and ${plural(preview.connections, "connection")}${preview.implied_connections > 0 ? ` (${preview.implied_connections} more follow from the order of the steps)` : ""}.`}
            </p>
            {preview.positions_discarded && (
              <InlineMessage tone="warning">The positions in the file are not kept; the BPMN view lays the steps out automatically.</InlineMessage>
            )}
            {preview.dropped.length > 0 && (
              <div className="stack" style={{ gap: "var(--space-1)" }}>
                <span>Not carried over, because a workflow has no field for it:</span>
                <ul style={{ margin: 0 }} aria-label="Content not carried over">
                  {preview.dropped.map((item) => <li key={item.kind}>{`${item.kind}: ${item.count}`}</li>)}
                </ul>
              </div>
            )}
            {preview.warnings.length > 0 && (
              <ul style={{ margin: 0 }} aria-label="Warnings">
                {preview.warnings.map((warning) => <li key={warning}>{warning}</li>)}
              </ul>
            )}
          </div>
        )}
        <FormActions
          error={error} onCancel={onClose} saveLabel="Import" saveDisabled={busy || !xml || !title.trim()}
          onSave={() => void send()}
        />
      </div>
    </Modal>
  );
}
