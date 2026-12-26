/**
 * Module: modules/stakeholders/PersonaListView
 *
 * The Persona list shared by the project page (`ProjectPersonasPage`) and the
 * organisation panel (`OrgPersonasPanel`): `RecordListView` configured with
 * Persona's own columns (Role, Weight) and its create form. The two callers
 * only differ in how they fetch, where a row navigates, and whether a Scope
 * column and the project's effective weight are shown, so those are props.
 * The "Show hidden" filter and Visibility column are `RecordListView`'s.
 */
import { CellText } from "../../components/CellText";
import { PersonaFormModal } from "./PersonaFormModal";
import type { TagFilterState } from "../../hooks/useTagFilter";
import type { ProjectScopeState } from "../../hooks/useProjectScope";
import { PeopleKindIcon } from "./PeopleKindIcon";
import { RecordListView, type RecordListPage } from "./RecordListView";
import type { Persona, PersonaFieldValues } from "./types";
import { PERSONA_SCOPE_LABEL, PERSONA_STATUS_LABEL, PERSONA_STATUS_TONE } from "./types";

export function PersonaListView({
  personas,
  ariaLabel,
  sectionKey,
  scopeLabel,
  emptyText,
  showScope,
  showEffectiveWeight,
  typeOptions,
  includeArchived,
  onIncludeArchivedChange,
  statusFilter,
  onStatusFilterChange,
  includeHidden,
  onIncludeHiddenChange,
  onShowHidden,
  onOpen,
  tagFilter,
  projectScope,
  page,
  exportRecords,
  onCreate,
}: {
  personas: Persona[];
  ariaLabel: string;
  sectionKey: string;
  /** "project" / "organisation", for the create modal's title. */
  scopeLabel: string;
  emptyText: string;
  showScope: boolean;
  showEffectiveWeight: boolean;
  typeOptions: { value: string; label: string }[];
  includeArchived: boolean;
  onIncludeArchivedChange: (next: boolean) => void;
  /** The Status filter, when the caller holds it; see `RecordListView`. */
  statusFilter?: string;
  onStatusFilterChange?: (next: string) => void;
  includeHidden?: boolean;
  /** Offered on the project page only; omit where there is nothing to hide. */
  onIncludeHiddenChange?: (next: boolean) => void;
  /** Re-shows a hidden persona in this project (the Visibility cell's "Show" action). */
  onShowHidden?: (persona: Persona) => void;
  onOpen: (persona: Persona) => void;
  /** The project's tag filter (state kept by the page); omit where tags are not offered. */
  tagFilter?: { projectId: string; filter: TagFilterState };
  /** The project page's list scope (state kept by the page); omit where related projects are not offered. */
  projectScope?: ProjectScopeState;
  /** The page header (title, actions, tabs) this list owns when it is a whole page. */
  page?: RecordListPage;
  /** Offers the shared Export and Import of Personas on a list page, or beside an organisation panel's New button: the project or organisation, and what to do after an import. */
  exportRecords?: { projectId?: string; organizationId?: string; onImported?: () => void };
  /** Resolves on success; a rejection keeps the modal open and shows its message. Omit when personas are created elsewhere. */
  onCreate?: (values: PersonaFieldValues) => Promise<void>;
}) {
  return (
    <RecordListView<Persona, PersonaFieldValues>
      records={personas}
      ariaLabel={ariaLabel}
      sectionKey={sectionKey}
      noun="Persona"
      scopeLabel={scopeLabel}
      emptyText={emptyText}
      showScope={showScope}
      statusLabel={PERSONA_STATUS_LABEL}
      statusTone={PERSONA_STATUS_TONE}
      scopeLabels={PERSONA_SCOPE_LABEL}
      typeName={(p) => p.persona_type_name}
      nameIcon={() => <PeopleKindIcon kind="persona" />}
      searchText={(p) => `${p.unique_code} ${p.name} ${p.role_title}`}
      columnsBeforeType={[{ key: "role", label: "Role", sortable: true, sortValue: (p) => p.role_title || null, render: (p) => (p.role_title ? <CellText lines={2} maxWidth="14rem">{p.role_title}</CellText> : "—") }]}
      columnsAfterScope={[
        {
          key: "weight", label: "Weight", sortable: true,
          sortValue: (p) => (showEffectiveWeight ? p.effective_weight : p.weight),
          render: (p) => {
            const value = showEffectiveWeight ? p.effective_weight : p.weight;
            return value === null ? "—" : String(value);
          },
        },
      ]}
      includeArchived={includeArchived}
      onIncludeArchivedChange={onIncludeArchivedChange}
      statusFilter={statusFilter}
      onStatusFilterChange={onStatusFilterChange}
      includeHidden={includeHidden}
      onIncludeHiddenChange={onIncludeHiddenChange}
      onShowHidden={onShowHidden}
      onOpen={onOpen}
      tagFilter={tagFilter}
      placementType="persona"
      projectScope={projectScope}
      page={page}
      exportRecords={exportRecords && { ...exportRecords, recordType: "persona" }}
      onCreate={onCreate}
      renderCreateModal={onCreate ? (props) => <PersonaFormModal {...props} typeOptions={typeOptions} /> : undefined}
    />
  );
}
