/**
 * Module: modules/workflow_capture/StepDialogs
 *
 * The two dialogs that make something in a workflow's content: a new step and a connection between two steps.
 *
 * Design decisions:
 * - Both change the edited content (as one undo step) and store nothing; the editor's save stores it. A refusal the
 *   browser can tell (`connectionProblem`) is shown in the dialog.
 * - A new step has the same fields as the panel that edits one (`StepFields`). Its tags, links and comments are added once
 *   it is stored, because they need the step's record.
 *
 * External dependencies: `Modal`, `FormActions`, `contentModel`.
 */
import { useState } from "react";

import { FormActions } from "../../components/FormActions";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { TextField } from "../../components/FormFields";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Modal } from "../../components/Modal";
import { labelOptions } from "../../utils/labelOptions";
import type { WorkflowApi, WorkflowScope } from "./api";
import { addFlow, addStep, connectionProblem, kindBetween, updateFlow, updateStep } from "./contentModel";
import { WORKFLOW_HELP } from "./help";
import { BLANK_STEP, placeMaker, type StepDraft } from "./stepDraft";
import { StepFields } from "./StepSettings";
import { FLOW_KIND_LABEL, NAME_MAX, type Flow, type FlowKind, type WorkflowContent } from "./types";
import { useWorkflowCode } from "./useWorkflowCode";
import type { WorkflowEditor } from "./useWorkflowEditor";

/**
 * @param content The edited content.
 * @param editor The editor whose content is changed.
 * @param under The step the new one is a child of, or `null` for the top level.
 * @param after The step the new one follows; takes the place of `under`.
 * @param calls Where the workflows that can be called are read from.
 * @param onCreated Called with the new step's id once it is in the content.
 * @param onCancel Closes the dialog.
 */
export function NewStepDialog({
  content, editor, under = null, after = null, calls, onCreated, onCancel,
}: {
  content: WorkflowContent;
  editor: Pick<WorkflowEditor, "edit">;
  under?: string | null;
  after?: string | null;
  calls: { client: WorkflowApi; scope: WorkflowScope; workflowId: string };
  onCreated: (id: string) => void;
  onCancel: () => void;
}) {
  const [draft, setDraft] = useState<StepDraft>(BLANK_STEP);
  const places = placeMaker(editor);
  const save = () => {
    let id = "";
    editor.edit((c) => {
      const made = addStep(c, {
        name: draft.name.trim(), step_type: draft.step_type, description: draft.description, lane_id: draft.lane_id,
        stage_id: draft.stage_id, parent_step_id: under, after_step_id: after,
      });
      id = made.id;
      return draft.call ? updateStep(made.content, made.id, { call: draft.call }) : made.content;
    });
    onCreated(id);
  };
  return (
    <Modal title="New step" size="lg" onClose={onCancel}>
      <div className="stack">
        <StepFields
          content={content} draft={draft} places={places} calls={calls} canCall
          onChange={(patch) => setDraft((prev) => ({ ...prev, ...patch }))}
        />
        <FormActions onCancel={onCancel} saveDisabled={draft.name.trim() === ""} onSave={save} />
      </div>
    </Modal>
  );
}

/**
 * @param content The edited content.
 * @param editor The editor whose content is changed.
 * @param initial The connection being edited; omit to create.
 * @param from The step a new connection starts at, when it is opened from that step.
 * @param to The step a new connection ends at.
 * @param onDone Called with the connection's id once it is in the content.
 * @param onCancel Closes the dialog.
 */
export function ConnectionDialog({
  content, editor, initial, from = "", to = "", onDone, onCancel,
}: {
  content: WorkflowContent;
  editor: Pick<WorkflowEditor, "edit">;
  initial?: Flow;
  from?: string;
  to?: string;
  onDone: (id: string) => void;
  onCancel: () => void;
}) {
  const code = useWorkflowCode(content.steps[0]?.organization_id);
  const [source, setSource] = useState(initial?.source_step_id ?? from);
  const [target, setTarget] = useState(initial?.target_step_id ?? to);
  const [kind, setKind] = useState<FlowKind | null>(initial?.flow_kind ?? null);
  const [label, setLabel] = useState(initial?.label ?? "");
  const steps = [...content.steps].sort((a, b) => a.position - b.position)
    .map((s) => ({ value: s.id, label: `${code(s.unique_code)} ${s.name}` }));
  const chosen: FlowKind = kind ?? (source && target ? kindBetween(content, source, target) : "sequence");
  const otherFlows = initial ? { ...content, flows: content.flows.filter((f) => f.id !== initial.id) } : content;
  const problem = source && target ? connectionProblem(otherFlows, chosen, source, target, label) : null;
  const save = () => {
    let id = initial?.id ?? "";
    editor.edit((c) => {
      if (initial) return updateFlow(c, initial.id, { source_step_id: source, target_step_id: target, flow_kind: chosen, label });
      const made = addFlow(c, { source, target, kind: chosen, label });
      id = made.id;
      return made.content;
    });
    onDone(id);
  };
  return (
    <Modal title={initial ? "Edit connection" : "New connection"} onClose={onCancel}>
      <div className="stack">
        <FormGrid minColumn="14rem">
          <FormGridFull>
            <LabeledSelect helpNotNeeded required label="From step" value={source} options={steps} onChange={setSource} />
          </FormGridFull>
          <FormGridFull>
            <LabeledSelect helpNotNeeded required label="To step" value={target} options={steps} onChange={setTarget} />
          </FormGridFull>
          <LabeledSelect
            label="Kind" help={WORKFLOW_HELP.flowKind} placeholder={null} value={chosen}
            onChange={(value) => setKind(value as FlowKind)} options={labelOptions(FLOW_KIND_LABEL)}
          />
          <TextField label="Label" help={WORKFLOW_HELP.flowLabel} value={label} onChange={setLabel} inputProps={{ maxLength: NAME_MAX }} />
        </FormGrid>
        <FormActions error={problem} onCancel={onCancel} saveDisabled={!source || !target || problem !== null} onSave={save} />
      </div>
    </Modal>
  );
}
