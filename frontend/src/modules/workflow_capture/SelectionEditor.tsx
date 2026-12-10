/**
 * Module: modules/workflow_capture/SelectionEditor
 *
 * The editor of the element a person opens on the BPMN or Service blueprint view: a step, a connection (explicit or implied),
 * a pool or lane, or a stage. It is drawn inside the popover that opens on the element (`CanvasEditorPopover`).
 *
 * Responsibilities:
 * - Show the selected step (`StepSettings`) with the actions that connect from it and delete it.
 * - Show the selected connection (`FlowSettings`): its ends, kind and label; make an implied one explicit; delete one.
 * - Show the selected pool, lane (`LaneEditor`) or stage (`StageEditor`).
 *
 * Design decisions:
 * - The editor is chosen by the selection alone, and draws nothing when the selected element no longer exists, so a
 *   deleted or undone element leaves no stale editor.
 * - A read-only viewer sees the same editors with every field unavailable.
 * - The workflow's own settings are not here: the Configuration tab holds them (`WorkflowSettingsPanel`).
 *
 * External dependencies: `StepSettings`, `LaneStageEditors`, the module's API.
 */
import { useState } from "react";

import { ActionMenu } from "../../components/ActionMenu";
import { Badge } from "../../components/Badge";
import { HeadedSection } from "../../components/HeadedSection";
import { LabeledSelect } from "../../components/LabeledSelect";
import { RecordFieldGroup } from "../../components/RecordDetailParts";
import { useToast } from "../../context/ToastContext";
import { labelOptions } from "../../utils/labelOptions";
import type { WorkflowApi, WorkflowScope } from "./api";
import { CommitField } from "./CommitFields";
import { addFlow, connectionProblem, removeFlow, removeStep, updateFlow } from "./contentModel";
import { WORKFLOW_HELP } from "./help";
import { LaneEditor, StageEditor } from "./LaneStageEditors";
import { StepDeleteDialog, StepSettings } from "./StepSettings";
import { FLOW_KIND_LABEL, type FlowKind, type WorkflowContent, type WorkflowDetail } from "./types";
import type { WorkflowEditor } from "./useWorkflowEditor";
import { impliedEnds, type ViewSelection } from "./viewSelection";

/**
 * @param content The edited content.
 * @param editor The editor whose content is changed.
 * @param editable Whether the viewer may change the content.
 * @param client The module's API.
 * @param scope The project or organisation the page is in.
 * @param workflow The workflow as the page loaded it.
 * @param projectId The project the page is in; omit on the organisation's pages.
 * @param codeOf A step's code as the viewer sees it.
 * @param selection What is open for editing.
 * @param onSelect Selects something, or clears the selection with `null`.
 * @param showAreas Whether a lane's area is offered (the Service blueprint view groups lanes by area).
 * @param onConnectFrom Opens the connection dialog from a step.
 * @param onClose Closes the editor and leaves the element selected.
 * @param context Words only a screen reader hears, telling these groups from those of another workflow ("of WFL-001").
 */
export function SelectionEditor({
  content, editor, editable, client, scope, workflow, projectId, codeOf, selection, onSelect, showAreas, onConnectFrom, onClose,
  context,
}: {
  content: WorkflowContent;
  editor: Pick<WorkflowEditor, "edit">;
  editable: boolean;
  client: WorkflowApi;
  scope: WorkflowScope;
  workflow: WorkflowDetail;
  projectId?: string;
  codeOf: (uniqueCode: string) => string;
  selection: ViewSelection;
  onSelect: (selection: ViewSelection | null) => void;
  showAreas: boolean;
  onConnectFrom: (stepId: string) => void;
  onClose: () => void;
  context?: string;
}) {
  const { showToast } = useToast();
  const [deleting, setDeleting] = useState<string | null>(null);
  const step = selection.kind === "step" ? content.steps.find((s) => s.id === selection.id) : undefined;
  const flow = selection.kind === "flow" ? content.flows.find((f) => f.id === selection.id) : undefined;
  const implied = selection.kind === "implied" ? impliedEnds(content, selection.id) : undefined;
  const lane = selection.kind === "lane" ? content.lanes.find((l) => l.id === selection.id) : undefined;
  const stage = selection.kind === "stage" ? content.stages.find((s) => s.id === selection.id) : undefined;
  const nameOf = (id: string) => content.steps.find((s) => s.id === id)?.name ?? "";
  const clear = () => onSelect(null);

  if (step) {
    return (
      <div className="stack">
        <HeadedSection
          title={step.unique_code ? `Step ${codeOf(step.unique_code)}` : "New step"} context={context}
          actions={(
            <span className="row" style={{ gap: "var(--space-1)" }}>
              {editable && (
                <ActionMenu
                  size="sm" triggerLabel={`Actions for ${step.name}`}
                  items={[
                    { label: "Connect from this step", onSelect: () => onConnectFrom(step.id) },
                    { label: "Delete step", danger: true, onSelect: () => setDeleting(step.id) },
                  ]}
                />
              )}
              <button type="button" className="btn btn-sm" onClick={onClose}>Close</button>
            </span>
          )}
        >
          <StepSettings
            step={step} content={content} editor={editor} editable={editable} client={client} scope={scope}
            workflowId={workflow.id} projectId={projectId}
          />
        </HeadedSection>
        {deleting === step.id && (
          <StepDeleteDialog
            step={step} codeOf={codeOf} onCancel={() => setDeleting(null)}
            onConfirm={(children) => {
              setDeleting(null);
              clear();
              editor.edit((c) => removeStep(c, step.id, children));
            }}
          />
        )}
      </div>
    );
  }

  if (flow || implied) {
    const ends = flow ?? implied;
    if (!ends) return null;
    const kind: FlowKind = ends.flow_kind;
    return (
      <HeadedSection
        title="Connection" context={context}
        titleExtra={implied ? <Badge tone="muted">Implied</Badge> : undefined}
        actions={<button type="button" className="btn btn-sm" onClick={onClose}>Close</button>}
      >
        <div className="stack">
          <RecordFieldGroup label="From" helpNotNeeded>{nameOf(ends.source_step_id)}</RecordFieldGroup>
          <RecordFieldGroup label="To" helpNotNeeded>{nameOf(ends.target_step_id)}</RecordFieldGroup>
          {flow ? (
            <>
              <LabeledSelect
                label="Kind" help={WORKFLOW_HELP.flowKind} placeholder={null} value={kind} disabled={!editable}
                options={labelOptions(FLOW_KIND_LABEL)}
                onChange={(next) => {
                  const others = { ...content, flows: content.flows.filter((f) => f.id !== flow.id) };
                  const problem = connectionProblem(others, next as FlowKind, flow.source_step_id, flow.target_step_id, flow.label);
                  if (problem) showToast(problem, "error");
                  else editor.edit((c) => updateFlow(c, flow.id, { flow_kind: next as FlowKind }));
                }}
              />
              <CommitField label="Label" value={flow.label} help={WORKFLOW_HELP.flowLabel} onCommit={(label) => editor.edit((c) => updateFlow(c, flow.id, { label }))} />
              {editable && (
                <div>
                  <button
                    type="button" className="btn btn-sm btn-danger"
                    onClick={() => { clear(); editor.edit((c) => removeFlow(c, flow.id)); }}
                  >
                    Delete connection
                  </button>
                </div>
              )}
            </>
          ) : (
            <>
              <RecordFieldGroup label="Kind" help={WORKFLOW_HELP.flowKind}>{FLOW_KIND_LABEL[kind]}</RecordFieldGroup>
              {editable && (
                <div>
                  <button
                    type="button" className="btn btn-sm"
                    onClick={() => {
                      let id = "";
                      editor.edit((c) => { const made = addFlow(c, { source: ends.source_step_id, target: ends.target_step_id, kind }); id = made.id; return made.content; });
                      onSelect({ kind: "flow", id });
                    }}
                  >
                    Make explicit
                  </button>
                </div>
              )}
            </>
          )}
        </div>
      </HeadedSection>
    );
  }

  if (lane) {
    return (
      <LaneEditor
        lane={lane} content={content} editor={editor} editable={editable} client={client} scope={scope} workflowId={workflow.id}
        showAreas={showAreas} context={context} onClose={onClose} onDeleted={clear}
      />
    );
  }

  if (stage) return <StageEditor stage={stage} editor={editor} editable={editable} context={context} onClose={onClose} onDeleted={clear} />;
  return null;
}
