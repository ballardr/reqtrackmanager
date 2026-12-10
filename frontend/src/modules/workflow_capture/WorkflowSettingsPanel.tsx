/**
 * Module: modules/workflow_capture/WorkflowSettingsPanel
 *
 * The workflow's own settings, drawn in the Configuration tab: the visible views, lane labels and failure handling, and the
 * lists of pools, lanes, areas and stages.
 *
 * Responsibilities:
 * - Show the lane label setting and the default failure mode, and the button that opens the workflow's settings form.
 * - Store the visible views at once (`setViews`), refusing to hide the last one.
 * - Draw the lists of pools, lanes, areas and stages (`WorkflowStructure`).
 *
 * Design decisions:
 * - The visible views are stored on the workflow at once (the server keeps what a hidden view stores), not with the edited
 *   content, so switching one never waits for Save.
 * - The BPMN and Service blueprint views carry none of this beside their diagrams; a person changes it here.
 * - A read-only viewer sees the same groups with every field unavailable.
 *
 * External dependencies: `WorkflowStructure`, the module's API.
 */
import { CheckboxField } from "../../components/FormFields";
import { HeadedSection } from "../../components/HeadedSection";
import { RecordFieldGroup } from "../../components/RecordDetailParts";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import type { WorkflowApi, WorkflowScope } from "./api";
import { WORKFLOW_HELP } from "./help";
import {
  CONNECTION_ROUTING_LABEL, LANE_LABEL_LABEL, LINE_NAMES_LABEL, VIEW_KIND_LABEL, VIEW_KINDS, type ViewKind, type WorkflowContent, type WorkflowDetail,
} from "./types";
import type { WorkflowEditor } from "./useWorkflowEditor";
import { WorkflowStructure } from "./WorkflowStructure";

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
        <div className="stack">
          <RecordFieldGroup label="Lane labels" help={WORKFLOW_HELP.laneLabel}>{LANE_LABEL_LABEL[workflow.lane_label]}</RecordFieldGroup>
          <RecordFieldGroup label="Line names" help={WORKFLOW_HELP.lineNames}>{LINE_NAMES_LABEL[workflow.line_names]}</RecordFieldGroup>
          <RecordFieldGroup label="Connection routing" help={WORKFLOW_HELP.connectionRouting}>{CONNECTION_ROUTING_LABEL[workflow.connection_routing]}</RecordFieldGroup>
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
        content={content} editor={editor} editable={editable} client={client} scope={scope} workflowId={workflow.id}
        context={context}
      />
    </div>
  );
}
