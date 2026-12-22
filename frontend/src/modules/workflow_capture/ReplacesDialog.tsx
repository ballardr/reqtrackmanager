/**
 * Module: modules/workflow_capture/ReplacesDialog
 *
 * Choosing the workflow of the project that a workflow replaces: the dialog the workflow page's "Replaces…" row opens.
 *
 * Responsibilities:
 * - List the project's other workflows that are not already replaced, with their codes, and record the choice.
 * - Say, in the result, whether the replaced workflow was withdrawn at once (the replacing workflow is Approved).
 *
 * Design decisions: only same-project workflows are offered, as the server accepts only those. The server refuses a
 * workflow that would make a cycle, so the dialog shows its message rather than filtering on a guess.
 *
 * External dependencies: the module's API, `Modal`, `FormActions`, `LabeledSelect`.
 */
import { useEffect, useState } from "react";

import { FormActions } from "../../components/FormActions";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Modal } from "../../components/Modal";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage } from "../../context/ToastContext";
import type { WorkflowApi } from "./api";
import { WORKFLOW_HELP } from "./help";
import type { Workflow, WorkflowDetail } from "./types";
import { useWorkflowCode } from "./useWorkflowCode";

/**
 * @param client The module's API.
 * @param projectId The project of both workflows.
 * @param workflow The replacing workflow.
 * @param onClose Closes the dialog.
 * @param onReplaced Takes the workflow as it is after the link was made, with the archive outcomes.
 */
export function ReplacesDialog({
  client, projectId, workflow, onClose, onReplaced,
}: {
  client: WorkflowApi;
  projectId: string;
  workflow: Pick<WorkflowDetail, "id" | "unique_code" | "replaces">;
  onClose: () => void;
  onReplaced: (updated: WorkflowDetail) => void;
}) {
  const code = useWorkflowCode(null);
  const [candidates, setCandidates] = useState<Workflow[] | null>(null);
  const [chosen, setChosen] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let live = true;
    client.list({ kind: "project", projectId }, { include_archived: false })
      .then((found) => {
        if (live) setCandidates(found.filter((item) => item.project_id === projectId));
      })
      .catch((err) => {
        if (live) setError(toErrorMessage(err, "The workflows could not be loaded."));
      });
    return () => { live = false; };
  }, [client, projectId]);

  const taken = new Set([workflow.id, ...workflow.replaces.map((ref) => ref.id)]);
  const options = (candidates ?? []).filter((item) => !taken.has(item.id))
    .map((item) => ({ value: item.id, label: `${code(item.unique_code)} ${item.title}` }));

  async function save() {
    setBusy(true);
    setError(null);
    try {
      onReplaced(await client.supersede(projectId, workflow.id, chosen));
    } catch (err) {
      setError(toErrorMessage(err, "The replacement could not be recorded."));
      setBusy(false);
    }
  }

  return (
    <Modal title={`${code(workflow.unique_code)} replaces`} onClose={onClose}>
      <div className="stack">
        <FormActions error={error} onCancel={onClose} saveLabel="Record" saveDisabled={busy || chosen === ""} onSave={() => void save()} />
        {candidates === null && !error && <Spinner />}
        {candidates !== null && (options.length === 0 ? (
          <p className="text-muted" style={{ margin: 0 }}>The project has no other workflow to replace.</p>
        ) : (
          <LabeledSelect
            label="Workflow replaced" required help={WORKFLOW_HELP.replacesChoice} placeholder="Choose a workflow" value={chosen}
            onChange={setChosen} options={options}
          />
        ))}
      </div>
    </Modal>
  );
}
