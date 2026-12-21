/**
 * Module: modules/context_strategy/ProjectStrategyTypesPanel
 *
 * A project's view of the Strategy types: a thin wrapper over the shared `ProjectTypeVocabularyPanel`
 * (`components/TypeVocabularyPanels.tsx`, which documents the shared behaviour) with the optional code prefix column.
 * The project can rename, reorder, disable or hide an organisation type, restore a hidden one, and add types of its
 * own. A project with no list of its own shows its parent project's, else the organisation's.
 *
 * Placement is `projectAdminSections` (Project Admin).
 */
import { ProjectTypeVocabularyPanel } from "../../components/TypeVocabularyPanels";
import { projectStrategyTypeApi } from "./api";

export function ProjectStrategyTypesPanel({ projectId }: { projectId: string }) {
  return (
    <ProjectTypeVocabularyPanel
      projectId={projectId}
      noun="Strategy"
      api={projectStrategyTypeApi}
      withCodePrefix
      help="This project's Strategy types: the organisation's types (with this project's own changes) plus any type added for this project only. Hiding or disabling a type affects only this project, and Strategies that already hold it keep it."
    />
  );
}
