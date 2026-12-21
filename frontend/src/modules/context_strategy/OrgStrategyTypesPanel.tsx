/**
 * Module: modules/context_strategy/OrgStrategyTypesPanel
 *
 * The organisation's list of Strategy types: a thin wrapper over the shared `OrgTypeVocabularyPanel`
 * (`components/TypeVocabularyPanels.tsx`, which documents the shared behaviour) with the optional code prefix column.
 * A type's prefix numbers the records of that type (`FUT-001`); a record keeps its code when its type changes.
 *
 * Placement is `orgAdminSections` (Org Management): a type list is configuration an organisation administrator manages,
 * because a type name scopes approval rights and Traceability rules.
 */
import { OrgTypeVocabularyPanel } from "../../components/TypeVocabularyPanels";
import { orgStrategyTypeApi } from "./api";
import type { StrategyTypeDefinition } from "./types";

export function OrgStrategyTypesPanel({ orgId }: { orgId: string }) {
  return (
    <OrgTypeVocabularyPanel<StrategyTypeDefinition>
      orgId={orgId}
      noun="Strategy"
      api={orgStrategyTypeApi}
      withCodePrefix
      help="The Strategy types every project in this organisation offers by default. Strategy and Future state are seeded for a new organisation. A type's code prefix numbers its records (FUT gives FUT-001); with no prefix a record takes the Strategy prefix. A project may rename, disable, hide or add types without changing this list."
    />
  );
}
