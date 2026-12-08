/**
 * Module: modules/workflow_capture/NewWorkflow
 *
 * Creating a workflow from a list: the "New workflow" button of the project and organisation lists, and the dialog the
 * Links panel's "Create new" opens (`linkedRecordCreators`).
 *
 * Responsibilities:
 * - Show the button only to someone who may author workflows in the scope.
 * - Create the workflow, apply its quick links and tags, and confirm it by its code.
 *
 * Dependencies: `WorkflowFormModal`, `useCommitQuickLinks`, `useCommitTags`, `useCreatedToast`, `useLinkedRecordSave`.
 */
import { Plus } from "lucide-react";
import { useEffect, useState } from "react";

import type { CollectedLink } from "../../api/artefactLinks";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useCommitQuickLinks } from "../../hooks/useCommitQuickLinks";
import { useCommitTags } from "../../hooks/useCommitTags";
import { useCreatedToast } from "../../hooks/useCreatedToast";
import { useLinkedRecordSave } from "../../hooks/useLinkedRecordSave";
import type { LinkedRecordCreatorProps } from "../types";
import { useWorkflowCode } from "./useWorkflowCode";
import { workflowApi, type WorkflowApi, type WorkflowScope } from "./api";
import { withProblems } from "./flowProblems";
import type { Capabilities, WorkflowValues } from "./types";
import { WorkflowFormModal } from "./WorkflowFormModal";

/** What the viewer may do in the scope; nothing until it is read, or when it cannot be. */
function useCapabilities(client: WorkflowApi, scope: WorkflowScope): Capabilities | null {
  const [capabilities, setCapabilities] = useState<Capabilities | null>(null);
  const id = scope.kind === "project" ? scope.projectId : scope.organizationId;
  useEffect(() => {
    let live = true;
    const asked: WorkflowScope = scope.kind === "project" ? { kind: "project", projectId: id } : { kind: "org", organizationId: id };
    client.capabilities(asked).then((found) => { if (live) setCapabilities(found); }).catch(() => undefined);
    return () => { live = false; };
  }, [client, scope.kind, id]);
  return capabilities;
}

/**
 * @param scope The project or organisation the list belongs to.
 * @param onCreated Reloads the list.
 * @param client The API to use; defaults to the live one (a story injects its own).
 */
export function NewWorkflowButton({
  scope, onCreated, client = workflowApi,
}: { scope: WorkflowScope; onCreated: () => void; client?: WorkflowApi }) {
  const capabilities = useCapabilities(client, scope);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const projectId = scope.kind === "project" ? scope.projectId : "";
  const commitQuickLinks = useCommitQuickLinks(projectId, "workflow");
  const commitTags = useCommitTags(projectId, "workflow");
  const announceCreated = useCreatedToast(projectId, "workflow");
  const { showToast } = useToast();
  const code = useWorkflowCode(scope.kind === "org" ? scope.organizationId : null);

  async function create(values: WorkflowValues, quickLinks: CollectedLink[], tags: string[], activate: boolean) {
    setError(null);
    try {
      const created = await client.create(scope, values, activate).catch(withProblems);
      setOpen(false);
      if (scope.kind === "project") {
        announceCreated("Workflow", created);
        await commitQuickLinks(created.id, quickLinks);
        await commitTags(created.id, tags);
      } else {
        showToast(`Workflow ${code(created.unique_code)} created.`);
      }
      onCreated();
    } catch (err) {
      setError(toErrorMessage(err, "The workflow could not be created."));
    }
  }

  if (!capabilities?.manage_workflows) return null;
  return (
    <>
      <button type="button" className="btn btn-primary" onClick={() => { setError(null); setOpen(true); }}>
        <Plus aria-hidden="true" /> New workflow
      </button>
      {open && (
        <WorkflowFormModal
          client={client} scope={scope} error={error} canActivate={!capabilities.approval_required}
          onCancel={() => setOpen(false)} onSave={(...args) => void create(...args)}
        />
      )}
    </>
  );
}

/** A new workflow from another record's Links panel. */
export function CreateWorkflowDialog({
  projectId, onCreated, onCancel, client = workflowApi,
}: LinkedRecordCreatorProps & { client?: WorkflowApi }) {
  const scope: WorkflowScope = { kind: "project", projectId };
  const capabilities = useCapabilities(client, scope);
  const { error, save } = useLinkedRecordSave(projectId, "workflow", "Workflow", onCreated);
  return (
    <WorkflowFormModal
      client={client} scope={scope} error={error} onCancel={onCancel}
      canActivate={capabilities ? !capabilities.approval_required : false}
      onSave={(values, quickLinks, tags, activate) => save(
        () => client.create(scope, values, activate).catch(withProblems), quickLinks, tags,
      )}
    />
  );
}
