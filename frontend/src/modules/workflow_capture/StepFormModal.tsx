/**
 * Module: modules/workflow_capture/StepFormModal
 *
 * The create and edit dialog of a step: name, type, lane, on a service blueprint stage, what it calls where it may call a
 * diagram, and description, and when creating in a project also the quick-link and tag fields. Edit when `initial` is
 * passed.
 *
 * Design decisions:
 * - The description offers no pictures: a step has no attachments, and the workflow's are not its own.
 * - A call activity, and any step of a service blueprint, may call a diagram. Changing a step to a type that may not
 *   removes its call.
 */
import { useState } from "react";

import type { CollectedLink } from "../../api/artefactLinks";
import { FormActions } from "../../components/FormActions";
import { TextAreaField, TextField } from "../../components/FormFields";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { LabeledSelect } from "../../components/LabeledSelect";
import { MarkdownImageSourceContext } from "../../components/markdownImageSourceContext";
import { Modal } from "../../components/Modal";
import { QuickLinkField } from "../../components/QuickLinkField";
import { TagField } from "../../components/TagField";
import type { WorkflowApi, WorkflowScope } from "./api";
import { calledDiagramChange, callChoiceOf } from "./callChoice";
import { CallSelect } from "./CallParts";
import { useWorkflowCode } from "./useWorkflowCode";
import { WORKFLOW_HELP } from "./help";
import {
  NAME_MAX, STEP_TYPE_LABEL, TEXT_MAX, stepTypesFor, type Diagram, type Step, type StepType, type StepValues,
} from "./types";

/**
 * @param diagram The diagram the step belongs to: its lanes and kind decide what may be chosen.
 * @param projectId The project a new step is created in; omit for the organisation's workflows.
 * @param initial The step being edited; omit to create.
 * @param calls Where the diagrams that can be called are read from; omit to offer no call.
 * @param error A save error to show.
 * @param onCancel Closes the dialog.
 * @param onSave Called with the values, and when creating with the chosen links and tags.
 */
export function StepFormModal({
  diagram, projectId, initial, calls, error, onCancel, onSave,
}: {
  diagram: Diagram;
  projectId?: string;
  initial?: Step;
  calls?: { client: WorkflowApi; scope: WorkflowScope; workflowId: string };
  error?: string | null;
  onCancel: () => void;
  onSave: (values: StepValues, quickLinks: CollectedLink[], tags: string[]) => void;
}) {
  const types = stepTypesFor(diagram.kind);
  const [values, setValues] = useState<StepValues>(() => ({
    name: initial?.name ?? "", description: initial?.description ?? "",
    step_type: initial?.step_type ?? types[0], lane_id: initial?.lane_id ?? null,
    ...(diagram.kind === "service_blueprint" ? { stage_id: initial?.stage_id ?? null } : {}),
  }));
  const [quickLinks, setQuickLinks] = useState<CollectedLink[]>([]);
  const [tags, setTags] = useState<string[]>([]);
  const initialCall = callChoiceOf(initial?.call);
  const [call, setCall] = useState(initialCall);
  const mayCall = values.step_type === "call_activity" || diagram.kind === "service_blueprint";
  const code = useWorkflowCode(initial?.organization_id);
  const set = <K extends keyof StepValues>(key: K, value: StepValues[K]) => setValues((prev) => ({ ...prev, [key]: value }));
  // A type the diagram's kind does not offer stays selectable for a step that already has it.
  const offered = types.includes(values.step_type) ? types : [values.step_type, ...types];

  return (
    <Modal title={initial ? `Edit ${code(initial.unique_code)}` : "New step"} onClose={onCancel} size="lg">
      <div className="stack">
        <FormGrid minColumn="18rem">
          <FormGridFull>
            <TextField
              helpNotNeeded required label="Name" ariaLabel="Step name" value={values.name}
              onChange={(name) => set("name", name)} inputProps={{ maxLength: NAME_MAX }}
            />
          </FormGridFull>
          <LabeledSelect
            label="Type" help={WORKFLOW_HELP.stepType} placeholder={null} value={values.step_type}
            onChange={(value) => set("step_type", value as StepType)}
            options={offered.map((value) => ({ value, label: STEP_TYPE_LABEL[value] }))}
          />
          {diagram.kind !== "bpmn" && (
            <LabeledSelect
              label="Lane" help={WORKFLOW_HELP.stepLane} placeholder="No lane" value={values.lane_id ?? ""}
              onChange={(value) => set("lane_id", value || null)}
              options={diagram.lanes.map((lane) => ({ value: lane.id, label: lane.name }))}
            />
          )}
          {diagram.kind === "service_blueprint" && (
            <LabeledSelect
              label="Stage" help={WORKFLOW_HELP.blueprintStepStage} placeholder="No stage" value={values.stage_id ?? ""}
              onChange={(value) => set("stage_id", value || null)}
              options={diagram.stages.map((stage) => ({ value: stage.id, label: stage.name }))}
            />
          )}
          {calls && mayCall && (
            <FormGridFull>
              <CallSelect {...calls} diagramId={diagram.id} current={initial?.call} value={call} onChange={setCall} />
            </FormGridFull>
          )}
          <FormGridFull>
            <MarkdownImageSourceContext.Provider value={null}>
              <TextAreaField
                markdown label="Description" help={WORKFLOW_HELP.stepDescription} rows={4} value={values.description}
                onChange={(description) => set("description", description)} inputProps={{ maxLength: TEXT_MAX }}
              />
            </MarkdownImageSourceContext.Provider>
          </FormGridFull>
          {!initial && projectId && (
            <FormGridFull>
              <div className="stack">
                <QuickLinkField projectId={projectId} artefactType="workflow_step" value={quickLinks} onChange={setQuickLinks} />
                <TagField projectId={projectId} artefactType="workflow_step" value={tags} onChange={setTags} />
              </div>
            </FormGridFull>
          )}
        </FormGrid>
        <FormActions
          error={error} onCancel={onCancel} saveDisabled={values.name.trim() === ""}
          onSave={() => {
            const called = calledDiagramChange(initialCall, mayCall ? call : "");
            onSave(called === undefined ? values : { ...values, called_diagram_id: called }, quickLinks, tags);
          }}
        />
      </div>
    </Modal>
  );
}
