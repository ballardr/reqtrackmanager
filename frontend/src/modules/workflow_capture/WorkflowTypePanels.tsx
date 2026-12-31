/**
 * Module: modules/workflow_capture/WorkflowTypePanels
 *
 * The two tiers of the workflow type list on Workflow settings: the organisation's list (every project sees it by
 * default) and a project's effective list (its own additions, overrides and hidden organisation types). Thin wrappers
 * over the shared `OrgTypeVocabularyPanel` and `ProjectTypeVocabularyPanel` (`components/TypeVocabularyPanels.tsx`,
 * which documents the shared behaviour), each type carrying a definition that appears in the form's help. The list is
 * the Workflow settings card in most frequent use, so its card starts open, with the Add control in its heading row and
 * the explanation of the list as the heading's `(?)`.
 *
 * Gating is server-side: an organisation administrator changes the organisation's list and a person with project
 * settings authority a project's.
 */
import { OrgTypeVocabularyPanel, ProjectTypeVocabularyPanel } from "../../components/TypeVocabularyPanels";
import { orgWorkflowTypeApi, projectWorkflowTypeApi } from "./api";
import type { WorkflowTypeDefinition } from "./types";
import { WorkflowSettingsCard } from "./WorkflowSettingsCard";

const TITLE = "Workflow types";

const ORG_HELP =
  "The workflow types every project in this organisation offers by default (Data flow, User interaction and People and systems are added for a new organisation). A type can narrow a Traceability rule and who may approve a workflow, so renaming one changes what those match. A project may rename, disable or hide a type and add its own without changing this list.";

const PROJECT_HELP =
  "This project's workflow types: every active organisation type (with this project's own override, if any) and any type added for this project only. Source names where each type comes from. Changes here affect only this project. A definition written here replaces the organisation's for this project; clear it to show the organisation's again.";

const projectApi = {
  list: projectWorkflowTypeApi.list,
  createLocal: projectWorkflowTypeApi.createLocal,
  override: projectWorkflowTypeApi.override,
  move: projectWorkflowTypeApi.move,
  delete: projectWorkflowTypeApi.delete,
  listHidden: projectWorkflowTypeApi.listHidden,
  restore: projectWorkflowTypeApi.restore,
};

/** @param orgId The organisation whose list this edits. */
export function OrgWorkflowTypesPanel({ orgId }: { orgId: string }) {
  return (
    <WorkflowSettingsCard scope="organization" title={TITLE} help={ORG_HELP} defaultOpen headingActions>
      <OrgTypeVocabularyPanel<WorkflowTypeDefinition> orgId={orgId} noun="Workflow" api={orgWorkflowTypeApi} withDefinition />
    </WorkflowSettingsCard>
  );
}

/** @param projectId The project whose list this edits. */
export function ProjectWorkflowTypesPanel({ projectId }: { projectId: string }) {
  return (
    <WorkflowSettingsCard scope="project" title={TITLE} help={PROJECT_HELP} defaultOpen headingActions>
      <ProjectTypeVocabularyPanel projectId={projectId} noun="Workflow" api={projectApi} withDefinition />
    </WorkflowSettingsCard>
  );
}
