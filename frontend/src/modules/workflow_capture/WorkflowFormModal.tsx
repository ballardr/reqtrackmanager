/**
 * Module: modules/workflow_capture/WorkflowFormModal
 *
 * The create and edit dialog of a workflow: `WorkflowFields`, and when creating in a project also the quick-link and
 * tag fields. Edit when `initial` is passed.
 *
 * Design decisions:
 * - Save and activate is offered only when creating where no approval is required; the server checks again.
 * - An organisation's workflow takes no links or tags: both belong to a project.
 */
import { useState } from "react";

import type { CollectedLink } from "../../api/artefactLinks";
import { principalRef } from "../../api/types";
import { FormActions } from "../../components/FormActions";
import { Modal } from "../../components/Modal";
import { QuickLinkField } from "../../components/QuickLinkField";
import { TagField } from "../../components/TagField";
import { useWorkflowCode } from "./useWorkflowCode";
import type { WorkflowApi, WorkflowScope } from "./api";
import type { WorkflowDetail, WorkflowValues } from "./types";
import { WorkflowFields } from "./WorkflowFields";

const BLANK: WorkflowValues = {
  title: "", purpose: "", description: "", default_failure_description: "", default_failure_step_id: null,
  perspective: "current", lane_label: "name", line_names: "header", connection_routing: "merge",
  boundary_symbol: "cross", boundary_position: "on_edge", derived_from_workflow_id: null, owner: null,
};

function valuesOf(workflow: WorkflowDetail): WorkflowValues {
  return {
    title: workflow.title, purpose: workflow.purpose, description: workflow.description,
    default_failure_description: workflow.default_failure_description,
    default_failure_step_id: workflow.default_failure_step_id,
    perspective: workflow.perspective, lane_label: workflow.lane_label, line_names: workflow.line_names,
    connection_routing: workflow.connection_routing, boundary_symbol: workflow.boundary_symbol,
    boundary_position: workflow.boundary_position,
    derived_from_workflow_id: workflow.derived_from?.id ?? null,
    owner: principalRef(workflow.owner),
  };
}

/**
 * @param client The module's API.
 * @param scope The project or organisation the workflow belongs to.
 * @param initial The workflow being edited; omit to create.
 * @param error A save error to show.
 * @param onCancel Closes the dialog.
 * @param onSave Called with the values, and when creating with the chosen links, tags and whether to activate.
 * @param canActivate Offers Save and activate (a create where no approval is required).
 */
export function WorkflowFormModal({
  client, scope, initial, error, onCancel, onSave, canActivate = false,
}: {
  client: WorkflowApi;
  scope: WorkflowScope;
  initial?: WorkflowDetail;
  error?: string | null;
  onCancel: () => void;
  onSave: (values: WorkflowValues, quickLinks: CollectedLink[], tags: string[], activate: boolean) => void;
  canActivate?: boolean;
}) {
  const [values, setValues] = useState<WorkflowValues>(() => (initial ? valuesOf(initial) : BLANK));
  const [quickLinks, setQuickLinks] = useState<CollectedLink[]>([]);
  const [tags, setTags] = useState<string[]>([]);
  const code = useWorkflowCode(initial?.organization_id);
  const valid = values.title.trim() !== "";
  // A step handles failures only while the default failure mode says what happens.
  const sent = values.default_failure_description.trim() ? values : { ...values, default_failure_step_id: null };
  const heading = initial
    ? `Edit ${code(initial.unique_code)}`
    : scope.kind === "project" ? "New workflow" : "New organisation workflow";

  return (
    <Modal title={heading} onClose={onCancel} size="lg">
      <div className="stack">
        <WorkflowFields client={client} scope={scope} values={values} onChange={setValues} saved={initial} />
        {!initial && scope.kind === "project" && (
          <div className="stack">
            <QuickLinkField projectId={scope.projectId} artefactType="workflow" value={quickLinks} onChange={setQuickLinks} />
            <TagField projectId={scope.projectId} artefactType="workflow" value={tags} onChange={setTags} />
          </div>
        )}
        <FormActions
          error={error} onCancel={onCancel} saveDisabled={!valid}
          onSave={() => onSave(sent, quickLinks, tags, false)}
          onSaveAndActivate={!initial && canActivate ? () => onSave(sent, quickLinks, tags, true) : undefined}
        />
      </div>
    </Modal>
  );
}
