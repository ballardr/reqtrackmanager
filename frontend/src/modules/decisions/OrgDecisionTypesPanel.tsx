/**
 * Module: modules/decisions/OrgDecisionTypesPanel
 *
 * The organisation tier of the Decision type list: a thin wrapper over the shared `OrgTypeVocabularyPanel`, registered
 * on `orgAdminSections`. Gated server-side on the organisation administrator role.
 */
import { OrgTypeVocabularyPanel } from "../../components/TypeVocabularyPanels";
import { orgDecisionTypeApi } from "./api";

export function OrgDecisionTypesPanel({ orgId }: { orgId: string }) {
  return (
    <OrgTypeVocabularyPanel
      orgId={orgId}
      noun="Decision"
      api={orgDecisionTypeApi}
      inUseMessage="This type is still used by at least one project or Decision. Disable it instead of deleting it."
      help="The shared Decision type list every project in this organisation sees by default (Architecture, Design, Engineering, Strategy and Operational are added for a new organisation). A project may rename, reorder, disable, hide or add types without affecting this list or any other project."
    />
  );
}
