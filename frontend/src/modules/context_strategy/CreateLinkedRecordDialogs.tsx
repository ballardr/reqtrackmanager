/**
 * Module: modules/context_strategy/CreateLinkedRecordDialogs
 *
 * The "Create new" dialogs the Links panel shows for a Strategy (of any type), Guiding Principle and Open Question
 * (registered as `TierAModuleDefinition.linkedRecordCreators`). Each is the type's own form modal, as on its list page,
 * with quick links and tags; `useLinkedRecordSave` creates the record and reports its id.
 */
import { useLinkedRecordSave } from "../../hooks/useLinkedRecordSave";
import type { LinkedRecordCreatorProps } from "../types";
import { projectGuidingPrincipleApi, projectOpenQuestionApi, projectStrategyApi } from "./api";
import { GuidingPrincipleFormModal } from "./GuidingPrincipleFormModal";
import { OpenQuestionFormModal } from "./OpenQuestionFormModal";
import { StrategyFormModal } from "./StrategyFormModal";
import { useStrategyTypeChoices } from "./strategyTypes";

/** A new Strategy. */
export function CreateStrategyDialog({ projectId, onCreated, onCancel }: LinkedRecordCreatorProps) {
  const { error, save } = useLinkedRecordSave(projectId, "strategy", "Strategy", onCreated);
  const { choices } = useStrategyTypeChoices({ projectId });
  return (
    <StrategyFormModal
      scopeLabel="project" projectId={projectId} types={choices} error={error} onCancel={onCancel}
      onSave={(values, quickLinks, tags) => save(() => projectStrategyApi.create(projectId, values), quickLinks, tags)}
    />
  );
}

/** A new Guiding Principle. */
export function CreateGuidingPrincipleDialog({ projectId, onCreated, onCancel }: LinkedRecordCreatorProps) {
  const { error, save } = useLinkedRecordSave(projectId, "guiding_principle", "Guiding Principle", onCreated);
  return (
    <GuidingPrincipleFormModal
      scopeLabel="project" projectId={projectId} error={error} onCancel={onCancel}
      onSave={(values, quickLinks, tags) => save(() => projectGuidingPrincipleApi.create(projectId, values), quickLinks, tags)}
    />
  );
}

/** A new Open Question. */
export function CreateOpenQuestionDialog({ projectId, onCreated, onCancel }: LinkedRecordCreatorProps) {
  const { error, save } = useLinkedRecordSave(projectId, "open_question", "Open Question", onCreated);
  return (
    <OpenQuestionFormModal
      projectId={projectId} error={error} onCancel={onCancel}
      onSave={(values, quickLinks, tags) => save(() => projectOpenQuestionApi.create(projectId, values), quickLinks, tags)}
    />
  );
}
