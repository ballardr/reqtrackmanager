/**
 * Module: modules/workflow_capture/SelectionEditor
 *
 * The fields of the element a person opens on the BPMN or Service blueprint view: a step, a connection (explicit or
 * implied), a pool or lane, or a stage. They are the body of the element dialog (`ElementEditorDialog`), which holds the
 * title, the actions menu and Save.
 *
 * Responsibilities:
 * - Show the selected step (`StepSettings`, which holds its connections and, for a stored step, its tags, links and comments).
 * - Show the selected connection (`FlowFields`): its ends, kind and label; an implied one is read-only with Make explicit.
 * - Show the selected pool, lane (`LaneEditor`) or stage (`StageEditor`).
 *
 * Design decisions:
 * - The editor is chosen by the selection alone, and draws nothing when the selected element no longer exists.
 * - Every field reports each change at once (`live`) to the staged copy the dialog holds; nothing reaches the page's
 *   content until the dialog's Save.
 * - A read-only viewer sees the same editors with every field unavailable.
 * - The workflow's own settings are not here: the Configuration tab holds them (`WorkflowSettingsPanel`).
 *
 * External dependencies: `StepSettings`, `LaneStageEditors`, the module's API.
 */
import { Badge } from "../../components/Badge";
import { LabeledSelect } from "../../components/LabeledSelect";
import { RecordFieldGroup } from "../../components/RecordDetailParts";
import { useToast } from "../../context/ToastContext";
import { labelOptions } from "../../utils/labelOptions";
import type { WorkflowApi, WorkflowScope } from "./api";
import { CommitField } from "./CommitFields";
import { addFlow, connectionProblem, updateFlow } from "./contentModel";
import { WORKFLOW_HELP } from "./help";
import { LaneEditor, StageEditor } from "./LaneStageEditors";
import { StepSettings } from "./StepSettings";
import { FLOW_KIND_LABEL, type FlowKind, type WorkflowContent, type WorkflowDetail } from "./types";
import type { WorkflowEditor } from "./useWorkflowEditor";
import { impliedEnds, type ViewSelection } from "./viewSelection";

/**
 * @param content The staged content the fields change.
 * @param editor The editor whose content is changed (the dialog's staged copy).
 * @param commit Applies a change to the staged content and stores the result in the page at once; returns the content after it.
 * @param editable Whether the viewer may change the content.
 * @param client The module's API.
 * @param scope The project or organisation the page is in.
 * @param workflow The workflow as the page loaded it.
 * @param projectId The project the page is in; omit on the organisation's pages.
 * @param selection What is open for editing.
 * @param onSelect Selects something, or clears the selection with `null`.
 * @param showAreas Whether a lane's area is offered (the Service blueprint view groups lanes by area).
 */
export function SelectionEditor({
  content, editor, commit, editable, client, scope, workflow, projectId, selection, onSelect, showAreas,
}: {
  content: WorkflowContent;
  editor: Pick<WorkflowEditor, "edit">;
  commit: (change: (content: WorkflowContent) => WorkflowContent) => WorkflowContent;
  editable: boolean;
  client: WorkflowApi;
  scope: WorkflowScope;
  workflow: WorkflowDetail;
  projectId?: string;
  selection: ViewSelection;
  onSelect: (selection: ViewSelection | null) => void;
  showAreas: boolean;
}) {
  const { showToast } = useToast();
  const step = selection.kind === "step" ? content.steps.find((s) => s.id === selection.id) : undefined;
  const flow = selection.kind === "flow" ? content.flows.find((f) => f.id === selection.id) : undefined;
  const implied = selection.kind === "implied" ? impliedEnds(content, selection.id) : undefined;
  const lane = selection.kind === "lane" ? content.lanes.find((l) => l.id === selection.id) : undefined;
  const stage = selection.kind === "stage" ? content.stages.find((s) => s.id === selection.id) : undefined;
  const nameOf = (id: string) => content.steps.find((s) => s.id === id)?.name ?? "";

  if (step) {
    return (
      <StepSettings
        step={step} content={content} editor={editor} editable={editable} client={client} scope={scope}
        workflowId={workflow.id} projectId={projectId} live
      />
    );
  }

  const ends = flow ?? implied;
  if (ends) {
    const kind: FlowKind = ends.flow_kind;
    return (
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
            <CommitField
              label="Label" value={flow.label} live disabled={!editable} help={WORKFLOW_HELP.flowLabel}
              onCommit={(label) => editor.edit((c) => updateFlow(c, flow.id, { label }))}
            />
          </>
        ) : (
          <>
            <RecordFieldGroup label="Kind" help={WORKFLOW_HELP.flowKind}>{FLOW_KIND_LABEL[kind]}</RecordFieldGroup>
            <div className="row" style={{ gap: "var(--space-2)" }}>
              <Badge tone="muted">Implied</Badge>
              {editable && (
                <button
                  type="button" className="btn btn-sm"
                  onClick={() => {
                    let id = "";
                    commit((c) => { const made = addFlow(c, { source: ends.source_step_id, target: ends.target_step_id, kind }); id = made.id; return made.content; });
                    onSelect({ kind: "flow", id });
                  }}
                >
                  Make explicit
                </button>
              )}
            </div>
          </>
        )}
      </div>
    );
  }

  if (lane) {
    return (
      <LaneEditor
        lane={lane} content={content} editor={editor} editable={editable} client={client} scope={scope} workflowId={workflow.id}
        showAreas={showAreas}
      />
    );
  }

  if (stage) return <StageEditor stage={stage} editor={editor} editable={editable} />;
  return null;
}
