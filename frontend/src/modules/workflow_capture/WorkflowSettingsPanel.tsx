/**
 * Module: modules/workflow_capture/WorkflowSettingsPanel
 *
 * The workflow's own settings, drawn in the Configuration tab: the visible views, lane labels and failure handling, and the
 * lists of pools, lanes, areas and stages.
 *
 * Responsibilities:
 * - Show the lane label, line name and connection routing settings and the default failure mode (as formatted text) in
 *   one grid, and the button that opens the workflow's settings form.
 * - Store the visible views at once (`setViews`), refusing to hide the last one.
 * - Draw the lists of pools, lanes, areas and stages (`WorkflowStructure`).
 *
 * Design decisions:
 * - The visible views are stored on the workflow at once (the server keeps what a hidden view stores), not with the edited
 *   content, so switching one never waits for Save.
 * - The BPMN and Service blueprint views carry none of this beside their diagrams; a person changes it here.
 * - The settings are read here and changed in the workflow's settings form, the one place that stores them; the grid puts
 *   short values side by side (`FormGrid`) and the views in one captioned group with one `(?)`.
 * - A read-only viewer sees the same groups with every field unavailable.
 *
 * External dependencies: `WorkflowStructure`, the module's API.
 */
import { CheckboxField } from "../../components/FormFields";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { HeadedSection } from "../../components/HeadedSection";
import { MarkdownView } from "../../components/MarkdownView";
import { RecordFieldGroup } from "../../components/RecordDetailParts";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import type { WorkflowApi, WorkflowScope } from "./api";
import { WORKFLOW_HELP } from "./help";
import {
  BOUNDARY_POSITION_LABEL, BOUNDARY_SYMBOL_LABEL, CONNECTION_ROUTING_LABEL, LANE_LABEL_LABEL, LINE_NAMES_LABEL, VIEW_KIND_LABEL, VIEW_KINDS, type ViewKind, type WorkflowContent, type WorkflowDetail,
} from "./types";
import type { WorkflowEditor } from "./useWorkflowEditor";
import { WorkflowStructure } from "./WorkflowStructure";

/** The widest the default failure mode is read at, so a long paragraph does not run across the card. */
const TEXT_WIDTH = "44rem";

/**
 * @param content The edited content.
 * @param editor The editor whose content is changed.
 * @param editable Whether the viewer may change the content.
 * @param client The module's API.
 * @param scope The project or organisation the page is in.
 * @param workflow The workflow as the page loaded it.
 * @param onViewsChanged Called after the visible views were stored, to reload the workflow.
 * @param onEditWorkflow Opens the workflow's own settings form.
 * @param context Words only a screen reader hears, telling these groups from those of another workflow ("of WFL-001").
 */
export function WorkflowSettingsPanel({
  content, editor, editable, client, scope, workflow, onViewsChanged, onEditWorkflow, context,
}: {
  content: WorkflowContent;
  editor: Pick<WorkflowEditor, "edit">;
  editable: boolean;
  client: WorkflowApi;
  scope: WorkflowScope;
  workflow: WorkflowDetail;
  onViewsChanged: () => void;
  onEditWorkflow?: () => void;
  context?: string;
}) {
  const { showToast } = useToast();

  async function changeViews(next: ViewKind[]) {
    try {
      await client.setViews(scope, workflow.id, next);
      onViewsChanged();
    } catch (err) {
      showToast(toErrorMessage(err, "The visible views could not be changed."), "error");
    }
  }

  const hidden = new Set(content.hidden_views);
  return (
    <div className="stack">
      <HeadedSection
        title="Workflow settings" context={context}
        actions={editable && onEditWorkflow ? <button type="button" className="btn btn-sm" onClick={onEditWorkflow}>Edit workflow</button> : undefined}
      >
        <FormGrid minColumn="13rem" legend={false}>
          <RecordFieldGroup label="Lane labels" help={WORKFLOW_HELP.laneLabel}>{LANE_LABEL_LABEL[workflow.lane_label]}</RecordFieldGroup>
          <RecordFieldGroup label="Line names" help={WORKFLOW_HELP.lineNames}>{LINE_NAMES_LABEL[workflow.line_names]}</RecordFieldGroup>
          <RecordFieldGroup label="Connection routing" help={WORKFLOW_HELP.connectionRouting}>{CONNECTION_ROUTING_LABEL[workflow.connection_routing]}</RecordFieldGroup>
          <RecordFieldGroup label="Boundary event symbol" help={WORKFLOW_HELP.boundarySymbol}>{BOUNDARY_SYMBOL_LABEL[workflow.boundary_symbol]}</RecordFieldGroup>
          <RecordFieldGroup label="Boundary event position" help={WORKFLOW_HELP.boundaryPosition}>{BOUNDARY_POSITION_LABEL[workflow.boundary_position]}</RecordFieldGroup>
          <FormGridFull>
            <RecordFieldGroup label="Visible views" help={WORKFLOW_HELP.views}>
              <div className="row" role="group" aria-label="Visible views" style={{ gap: "var(--space-2) var(--space-5)" }}>
                {VIEW_KINDS.map((view) => {
                  const last = !hidden.has(view) && VIEW_KINDS.length - hidden.size <= 1;
                  return (
                    <CheckboxField
                      key={view} label={VIEW_KIND_LABEL[view]} checked={!hidden.has(view)} disabled={!editable || last}
                      title={last ? "At least one view stays visible." : undefined} ariaLabel={`Show the ${VIEW_KIND_LABEL[view]} view`} helpNotNeeded
                      onChange={(on) => void changeViews(VIEW_KINDS.filter((v) => (v === view ? !on : hidden.has(v))))}
                    />
                  );
                })}
              </div>
            </RecordFieldGroup>
          </FormGridFull>
          {workflow.default_failure_description && (
            <FormGridFull>
              <div style={{ maxWidth: TEXT_WIDTH }}>
                <RecordFieldGroup label="Default failure mode" help={WORKFLOW_HELP.defaultFailure}>
                  <MarkdownView text={workflow.default_failure_description} />
                </RecordFieldGroup>
              </div>
            </FormGridFull>
          )}
        </FormGrid>
      </HeadedSection>
      <WorkflowStructure
        content={content} editor={editor} editable={editable} client={client} scope={scope} workflowId={workflow.id}
        context={context}
      />
    </div>
  );
}
