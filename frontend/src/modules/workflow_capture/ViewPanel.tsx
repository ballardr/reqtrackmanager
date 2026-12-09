/**
 * Module: modules/workflow_capture/ViewPanel
 *
 * The panel beside the BPMN and Blueprint canvases: the selected step's settings, the selected connection's, a selected
 * pool or lane's details, and with nothing selected the workflow's own settings.
 *
 * Responsibilities:
 * - Show the selected step (`StepSettings`) with the actions that connect from it and delete it.
 * - Show the selected connection (`FlowSettings`): its ends, kind and label; make an implied one explicit; delete one.
 * - With nothing selected show the workflow's settings: the visible views, lane labels and failure handling, and the lists of
 *   pools, lanes, areas and stages (`WorkflowStructure`).
 *
 * Design decisions:
 * - The visible views are stored on the workflow at once (the server keeps what a hidden view stores), not with the edited
 *   content, so switching one never waits for Save.
 * - A read-only viewer sees the same panels with every field unavailable.
 *
 * External dependencies: `StepSettings`, `WorkflowStructure`, the module's API.
 */
import { useState } from "react";

import { ActionMenu } from "../../components/ActionMenu";
import { Badge } from "../../components/Badge";
import { CheckboxField } from "../../components/FormFields";
import { HeadedSection } from "../../components/HeadedSection";
import { LabeledSelect } from "../../components/LabeledSelect";
import { RecordFieldGroup } from "../../components/RecordDetailParts";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { labelOptions } from "../../utils/labelOptions";
import type { WorkflowApi, WorkflowScope } from "./api";
import { CommitField } from "./CommitFields";
import { addFlow, connectionProblem, removeFlow, removeStep, updateFlow } from "./contentModel";
import { WORKFLOW_HELP } from "./help";
import { StepDeleteDialog, StepSettings } from "./StepSettings";
import {
  FLOW_KIND_LABEL, LANE_LABEL_LABEL, VIEW_KIND_LABEL, VIEW_KINDS, type FlowKind, type ViewKind, type WorkflowContent,
  type WorkflowDetail,
} from "./types";
import type { WorkflowEditor } from "./useWorkflowEditor";
import { WorkflowStructure } from "./WorkflowStructure";

/** What a canvas has selected: a step, a pool or lane, a stage, or a connection (explicit or implied). */
export interface ViewSelection {
  kind: "step" | "lane" | "stage" | "flow" | "implied";
  id: string;
}

/** The connection an implied-connection id stands for: `implied-<source>-<target>`. */
const impliedEnds = (content: WorkflowContent, id: string) =>
  content.implied_flows.find((f) => `implied-${f.source_step_id}-${f.target_step_id}` === id);

/**
 * @param content The edited content.
 * @param editor The editor whose content is changed.
 * @param editable Whether the viewer may change the content.
 * @param client The module's API.
 * @param scope The project or organisation the page is in.
 * @param workflow The workflow as the page loaded it.
 * @param projectId The project the page is in; omit on the organisation's pages.
 * @param codeOf A step's code as the viewer sees it.
 * @param selection What the canvas has selected.
 * @param onSelect Selects something, or clears the selection with `null`.
 * @param show Which of the area and stage lists the view has.
 * @param onConnectFrom Opens the connection dialog from a step.
 * @param onViewsChanged Called after the visible views were stored, to reload the workflow.
 * @param onEditWorkflow Opens the workflow's own settings form.
 * @param context Words only a screen reader hears, telling these groups from those of another workflow ("of WFL-001").
 */
export function ViewPanel({
  content, editor, editable, client, scope, workflow, projectId, codeOf, selection, onSelect, show, onConnectFrom, onViewsChanged,
  onEditWorkflow, context,
}: {
  content: WorkflowContent;
  editor: Pick<WorkflowEditor, "edit">;
  editable: boolean;
  client: WorkflowApi;
  scope: WorkflowScope;
  workflow: WorkflowDetail;
  projectId?: string;
  codeOf: (uniqueCode: string) => string;
  selection: ViewSelection | null;
  onSelect: (selection: ViewSelection | null) => void;
  show: { areas: boolean; stages: boolean };
  onConnectFrom: (stepId: string) => void;
  onViewsChanged: () => void;
  onEditWorkflow?: () => void;
  context?: string;
}) {
  const { showToast } = useToast();
  const [deleting, setDeleting] = useState<string | null>(null);
  const step = selection?.kind === "step" ? content.steps.find((s) => s.id === selection.id) : undefined;
  const flow = selection?.kind === "flow" ? content.flows.find((f) => f.id === selection.id) : undefined;
  const implied = selection?.kind === "implied" ? impliedEnds(content, selection.id) : undefined;
  const nameOf = (id: string) => content.steps.find((s) => s.id === id)?.name ?? "";

  async function changeViews(next: ViewKind[]) {
    try {
      await client.setViews(scope, workflow.id, next);
      onViewsChanged();
    } catch (err) {
      showToast(toErrorMessage(err, "The visible views could not be changed."), "error");
    }
  }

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
              <button type="button" className="btn btn-sm" onClick={() => onSelect(null)}>Close</button>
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
              onSelect(null);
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
        actions={<button type="button" className="btn btn-sm" onClick={() => onSelect(null)}>Close</button>}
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
                    onClick={() => { onSelect(null); editor.edit((c) => removeFlow(c, flow.id)); }}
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

  const hidden = new Set(content.hidden_views);
  return (
    <div className="stack">
      <HeadedSection
        title="Workflow settings" context={context}
        actions={editable && onEditWorkflow ? <button type="button" className="btn btn-sm" onClick={onEditWorkflow}>Edit workflow</button> : undefined}
      >
        <div className="stack">
          <RecordFieldGroup label="Lane labels" help={WORKFLOW_HELP.laneLabel}>{LANE_LABEL_LABEL[workflow.lane_label]}</RecordFieldGroup>
          {workflow.default_failure_description && (
            <RecordFieldGroup label="Default failure mode" help={WORKFLOW_HELP.defaultFailure}>{workflow.default_failure_description}</RecordFieldGroup>
          )}
          <div className="stack" role="group" aria-label="Visible views" style={{ gap: "var(--space-1)" }}>
            {VIEW_KINDS.map((view) => (
              <CheckboxField
                key={view} label={VIEW_KIND_LABEL[view]} checked={!hidden.has(view)}
                disabled={!editable || (!hidden.has(view) && VIEW_KINDS.length - hidden.size <= 1)}
                title={!hidden.has(view) && VIEW_KINDS.length - hidden.size <= 1 ? "At least one view stays visible." : undefined}
                ariaLabel={`Show the ${VIEW_KIND_LABEL[view]} view`} help={WORKFLOW_HELP.views}
                onChange={(on) => void changeViews(VIEW_KINDS.filter((v) => (v === view ? !on : hidden.has(v))))}
              />
            ))}
          </div>
        </div>
      </HeadedSection>
      <WorkflowStructure
        key={selection?.kind === "lane" ? selection.id : "none"}
        content={content} editor={editor} editable={editable} client={client} scope={scope} workflowId={workflow.id} show={show} context={context}
        initialOpen={selection?.kind === "lane" ? selection.id : null}
      />
    </div>
  );
}

