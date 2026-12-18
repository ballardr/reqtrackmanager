/**
 * Module: modules/decisions/ProjectDecisionTypesPanel
 *
 * The project tier of the Decision type list: a thin wrapper over the shared `ProjectTypeVocabularyPanel`, registered on
 * `projectAdminSections`. Every organisation type shows here with the project's rename, order and enabled state;
 * deleting an organisation type hides it in this project and "Add organisation defaults" shows hidden ones again. Gated
 * server-side on the Decision Owner role (composing with project manager).
 */
import { ProjectTypeVocabularyPanel } from "../../components/TypeVocabularyPanels";
import { projectDecisionTypeApi } from "./api";

export function ProjectDecisionTypesPanel({ projectId }: { projectId: string }) {
  return (
    <ProjectTypeVocabularyPanel
      projectId={projectId}
      noun="Decision"
      api={projectDecisionTypeApi}
      help="The Decision types offered when creating a Decision in this project: every active organisation type (with this project's own name, order and enabled state) plus any type added for this project only. Hiding or disabling a type here affects only this project, and a Decision already using it keeps it. A project with no changes of its own shows its nearest parent project's list."
    />
  );
}
