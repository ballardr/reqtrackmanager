/**
 * Module: components/StageCreateModal
 *
 * The dialog that adds a stage to a project, opened by Project Administration's "New stage" button so the Stages section
 * shows no empty fields until someone asks (docs/ux-style-guide.md, "Pattern: creation controls on demand").
 *
 * Responsibilities: collect the stage's name and the workflow governing its phases (with a shortcut, `onNewWorkflow`,
 * to define a new workflow whose result is selected through `workflowId`); hand the values to `onCreate`, closing only
 * on success (a refusal is already toasted). The caller controls the workflow choice because creating a workflow
 * elsewhere selects it here.
 */
import { Plus } from "lucide-react";
import { useState } from "react";

import type { StageWorkflow } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { FormActions } from "./FormActions";
import { TextField } from "./FormFields";
import { LabeledSelect } from "./LabeledSelect";
import { Modal } from "./Modal";

/**
 * @param workflows The project's workflows; the first one offered is the default.
 * @param workflowId The chosen workflow id (empty for the first one).
 * @param onWorkflowChange Called when another workflow is picked.
 * @param onNewWorkflow Opens the workflow editor; omitted where the project may not define workflows.
 * @param onCreate Creates the stage; resolves true when it exists (the dialog then closes).
 * @param onClose Closes the dialog.
 */
export function StageCreateModal({
  workflows: listed, workflowId, onWorkflowChange, onNewWorkflow, onCreate, onClose,
}: {
  workflows: StageWorkflow[];
  workflowId: string;
  onWorkflowChange: (id: string) => void;
  onNewWorkflow?: () => void;
  onCreate: (name: string, workflowId: string) => Promise<boolean>;
  onClose: () => void;
}) {
  const strings = useStrings();
  const workflows = listed.filter((w) => w.offered !== false);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const valid = name.trim() !== "";

  async function save() {
    if (!valid || busy) return;
    setBusy(true);
    const created = await onCreate(name, workflowId || workflows[0]?.id || "");
    setBusy(false);
    if (created) onClose();
  }

  return (
    <Modal title={strings.admin.newStage} onClose={onClose}>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); void save(); }}>
        <TextField helpNotNeeded required label={strings.admin.name} value={name} onChange={setName} inputProps={{ autoFocus: true }} />
        <LabeledSelect
          help={strings.help.stageWorkflowChoice} label={strings.stageWorkflows.workflow} placeholder={null}
          value={workflowId || workflows[0]?.id || ""} onChange={onWorkflowChange}
          options={workflows.map((w) => ({ value: w.id, label: w.name }))}
        />
        {onNewWorkflow && (
          <div>
            <button type="button" className="btn" onClick={onNewWorkflow}><Plus /> {strings.stageWorkflows.newWorkflow}</button>
          </div>
        )}
        <FormActions onCancel={onClose} onSave={() => void save()} saveLabel={strings.common.add} saveDisabled={!valid || busy} />
      </form>
    </Modal>
  );
}
