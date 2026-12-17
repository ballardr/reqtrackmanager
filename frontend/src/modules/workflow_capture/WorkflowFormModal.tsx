/**
 * Module: modules/workflow_capture/WorkflowFormModal
 *
 * The create and edit dialog of a workflow: `WorkflowFields`, and when creating in a project also the quick-link and
 * tag fields (between the core fields and the Advanced options). Edit when `initial` is passed.
 *
 * Design decisions:
 * - There is no Save and activate: a workflow is approved by an approver, never by its creator's convenience button.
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
import type { WorkflowScope } from "./api";
import { DEFAULT_SETTINGS, type WorkflowDetail, type WorkflowValues } from "./types";
import { WorkflowFields } from "./WorkflowFields";

const BLANK: WorkflowValues = { title: "", purpose: "", description: "", ...DEFAULT_SETTINGS, owner: null };

function valuesOf(workflow: WorkflowDetail): WorkflowValues {
  return {
    title: workflow.title, workflow_type_id: workflow.workflow_type_id, purpose: workflow.purpose, description: workflow.description,
    default_failure_description: workflow.default_failure_description,
    default_failure_step_id: workflow.default_failure_step_id,
    lane_label: workflow.lane_label, line_names: workflow.line_names,
    connection_routing: workflow.connection_routing, boundary_symbol: workflow.boundary_symbol,
    boundary_position: workflow.boundary_position,
    owner: principalRef(workflow.owner),
  };
}

/**
 * @param scope The project or organisation the workflow belongs to.
 * @param initial The workflow being edited; omit to create.
 * @param error A save error to show.
 * @param onCancel Closes the dialog.
 * @param onSave Called with the values, and when creating with the chosen links and tags.
 */
export function WorkflowFormModal({
  scope, initial, error, onCancel, onSave,
}: {
  scope: WorkflowScope;
  initial?: WorkflowDetail;
  error?: string | null;
  onCancel: () => void;
  onSave: (values: WorkflowValues, quickLinks: CollectedLink[], tags: string[]) => void;
}) {
  const [values, setValues] = useState<WorkflowValues>(() => (initial ? valuesOf(initial) : BLANK));
  const [quickLinks, setQuickLinks] = useState<CollectedLink[]>([]);
  const [tags, setTags] = useState<string[]>([]);
  const code = useWorkflowCode(initial?.organization_id);
  const valid = values.title.trim() !== "";
  // A step handles failures only while the default failure mode says what happens.
  const withFailure = values.default_failure_description.trim() ? values : { ...values, default_failure_step_id: null };
  // An unchanged type is left out of an edit, so saving other fields never re-checks a type the list does not offer.
  const sent = initial && values.workflow_type_id === initial.workflow_type_id
    ? (({ workflow_type_id: _unchanged, ...rest }) => rest)(withFailure)
    : withFailure;
  const heading = initial
    ? `Edit ${code(initial.unique_code)}`
    : scope.kind === "project" ? "New workflow" : "New organisation workflow";

  return (
    <Modal title={heading} onClose={onCancel} size="lg">
      <div className="stack">
        <WorkflowFields
          scope={scope} values={values} onChange={setValues} saved={initial}
          beforeAdvanced={!initial && scope.kind === "project" ? (
            <div className="stack">
              <QuickLinkField projectId={scope.projectId} artefactType="workflow" value={quickLinks} onChange={setQuickLinks} />
              <TagField projectId={scope.projectId} artefactType="workflow" value={tags} onChange={setTags} />
            </div>
          ) : undefined}
        />
        <FormActions
          error={error} onCancel={onCancel} saveDisabled={!valid}
          onSave={() => onSave(sent, quickLinks, tags)}
        />
      </div>
    </Modal>
  );
}
