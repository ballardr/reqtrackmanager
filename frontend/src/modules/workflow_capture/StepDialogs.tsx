/**
 * Module: modules/workflow_capture/StepDialogs
 *
 * The dialog that makes a step in a workflow's content: its fields, where it comes from and goes to, and a line saying
 * what it will create.
 *
 * Design decisions:
 * - The dialog changes the edited content (as one undo step) and stores nothing; the editor's save stores it. A refusal the
 *   browser can tell (`connectionProblem`) is shown in the dialog and blocks Save.
 * - A new step has the same fields as the panel that edits one (`StepFields`) and the same connection fields
 *   (`ConnectionFields`). Its tags, links and comments are added once it is stored, because they need the step's record.
 * - The step comes from the selected step, else from the last step of its level that is not an end event, so it is
 *   connected unless the person removes the connection; the plan says so when it is not.
 *
 * External dependencies: `Modal`, `FormActions`, `connectionPlan`, `StepConnectionFields`.
 */
import { useState } from "react";

import { FormActions } from "../../components/FormActions";
import { Modal } from "../../components/Modal";
import type { WorkflowApi, WorkflowScope } from "./api";
import { addStepWithConnections, blankConnection, defaultComesFrom, type WantedConnection } from "./connectionPlan";
import type { NewStep } from "./contentModel";
import { updateStep } from "./contentModel";
import { ConnectionFields } from "./StepConnectionFields";
import { BLANK_STEP, inheritedPlace, placeMaker, type StepDraft } from "./stepDraft";
import { StepFields } from "./StepSettings";
import type { WorkflowContent } from "./types";
import type { WorkflowEditor } from "./useWorkflowEditor";

/**
 * @param content The edited content.
 * @param editor The editor whose content is changed.
 * @param under The step the new one is a child of, or `null` for the top level.
 * @param after The step the new one comes from, in place of the last step that is not an end event.
 * @param initial Values the form starts with (a type chosen from a menu, a lane under a drop).
 * @param position Where the new step is drawn in the BPMN view, when it was dropped there.
 * @param calls Where the workflows that can be called are read from.
 * @param onCreated Called with the new step's id once it is in the content.
 * @param onCancel Closes the dialog.
 */
export function NewStepDialog({
  content, editor, under = null, after = null, initial, position = null, calls, onCreated, onCancel,
}: {
  content: WorkflowContent;
  editor: Pick<WorkflowEditor, "edit">;
  under?: string | null;
  after?: string | null;
  initial?: Partial<StepDraft>;
  position?: { x: number; y: number } | null;
  calls: { client: WorkflowApi; scope: WorkflowScope; workflowId: string };
  onCreated: (id: string) => void;
  onCancel: () => void;
}) {
  const [draft, setDraft] = useState<StepDraft>({ ...BLANK_STEP, ...initial });
  const level = (after ? content.steps.find((s) => s.id === after)?.parent_step_id : undefined) ?? under;
  const [rows, setRows] = useState<WantedConnection[]>(() => {
    const from = defaultComesFrom(content, after, level);
    return from ? [{ ...blankConnection("from"), stepId: from }] : [];
  });
  const places = placeMaker(editor);
  const values = (): NewStep => ({
    name: draft.name.trim(), step_type: draft.step_type, flow_role: draft.flow_role, trigger: draft.trigger, trigger_detail: draft.trigger_detail,
    description: draft.description,
    lane_id: draft.lane_id,
    stage_id: draft.stage_id, parent_step_id: level, x: position?.x ?? null, y: position?.y ?? null,
  });
  const plan = addStepWithConnections(content, values(), rows);
  const made = plan.content.steps.find((s) => s.id === plan.id);
  const inherited = made ? inheritedPlace(plan.content, made) : undefined;
  const save = () => {
    let id = "";
    editor.edit((c) => {
      const made = addStepWithConnections(c, values(), rows);
      id = made.id;
      return draft.call ? updateStep(made.content, made.id, { call: draft.call }) : made.content;
    });
    onCreated(id);
  };
  const change = (key: string, patch: Partial<WantedConnection>) => setRows((prev) => prev.map((r) => (r.key === key ? { ...r, ...patch } : r)));
  return (
    <Modal title="New step" size="lg" onClose={onCancel}>
      <div className="stack">
        <StepFields
          content={content} draft={draft} places={places} inherited={inherited} calls={calls} canCall live
          onChange={(patch) => setDraft((prev) => ({ ...prev, ...patch }))}
        />
        <ConnectionFields
          content={content} rows={rows} plan={plan} onChange={change}
          onRemove={(key) => setRows((prev) => prev.filter((r) => r.key !== key))}
          onAdd={(direction) => setRows((prev) => [...prev, blankConnection(direction)])}
        />
        <FormActions error={plan.problems[0] ?? null} onCancel={onCancel} saveDisabled={draft.name.trim() === "" || plan.problems.length > 0} onSave={save} />
      </div>
    </Modal>
  );
}
