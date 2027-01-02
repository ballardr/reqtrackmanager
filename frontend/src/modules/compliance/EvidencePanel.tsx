/**
 * Module: modules/compliance/EvidencePanel
 *
 * The project's supporting-evidence library (§13-§15), project-scoped rather than nested under one standard assignment, since
 * one piece of evidence may support requirements across several assignments. A `ListPageLayout` list (a table or tiles, its
 * search and filters in the address) with a `Modal` create flow; the page gives it the title and tab strip (`frame`). A row links to `EvidenceDetailPage` (files, links,
 * revalidation, archive): evidence carries attachments and a Links panel, so it is a page, not a `SidePanel`. Linking evidence
 * to a requirement is done from `RequirementAssessmentPanel` ("Link existing evidence", "Upload new evidence" reusing
 * `EvidenceFormModal`); this panel is the canonical list and create surface, not a second place to manage linkage.
 */
import { useState } from "react";

import { RecordCode } from "../../components/RecordCode";
import type { DirectoryColumn } from "../../components/DirectoryTable";
import { FilterCheckbox, FilterPanel } from "../../components/FilterPanel";
import { ListPageLayout } from "../../components/ListPageLayout";
import { RecordList } from "../../components/RecordList";
import { useViewMode } from "../../components/ViewToggle";
import { TagFilterField } from "../../components/TagFilterField";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import * as complianceApi from "./api";
import { EvidenceFormModal } from "./EvidenceFormModals";
import { COMPLIANCE_EVIDENCE_VALIDITY_STATE_LABEL, type ComplianceEvidence } from "./types";
import { useCommitQuickLinks } from "../../hooks/useCommitQuickLinks";
import { useCommitTags } from "../../hooks/useCommitTags";
import { useCreatedToast } from "../../hooks/useCreatedToast";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useMayCreateRecord } from "../../hooks/useMayCreateRecord";
import { usePageListEmpty } from "../../hooks/usePageListEmpty";
import { useTagFilter } from "../../hooks/useTagFilter";
import { useUrlFlag, useUrlText } from "../../hooks/useUrlFilter";
import { addSharedListFilters } from "../../utils/listFilterParams";
import { addSortParams, TIME_SORT_KEYS, useListSort } from "../../hooks/useListSort";
import { SortField } from "../../components/SortField";
import { sortRows, TIME_SORT_VALUES, type SortValue } from "../../utils/sortRows";
import { evidencePath } from "./paths";
import type { ProjectComplianceFrame } from "./projectPageFrame";

const NO_EVIDENCE: ComplianceEvidence[] = [];

/** Sortable value of each sortable column; the same text the cell shows, so the order matches what is read. */
const EVIDENCE_SORT_KEYS = ["title", "code", "issuing_organisation", "expiry_date", "validity", "status", ...TIME_SORT_KEYS] as const;
const EVIDENCE_SORT_VALUES: Record<string, (e: ComplianceEvidence) => SortValue> = {
  ...TIME_SORT_VALUES,
  title: (e) => e.title,
  code: (e) => e.unique_code,
  issuing_organisation: (e) => e.issuing_organisation,
  expiry_date: (e) => e.expiry_date,
  validity: (e) => COMPLIANCE_EVIDENCE_VALIDITY_STATE_LABEL[e.validity_state],
  status: (e) => (e.is_ended ? "Withdrawn" : "Active"),
};

/**
 * The evidence list for one project, with search, a "Show ended" filter, the tag and component filters and the Add evidence dialog.
 *
 * @param projectId The project whose evidence is listed.
 * @param frame The page's title and tab strip.
 */
export function EvidencePanel({ projectId, frame }: { projectId: string; frame: ProjectComplianceFrame }) {
  const { showToast } = useToast();
  const commitQuickLinks = useCommitQuickLinks(projectId, "compliance_evidence");
  const commitTags = useCommitTags(projectId, "compliance_evidence");
  const announceCreated = useCreatedToast(projectId, "compliance_evidence");
  const [evidence, setEvidence] = useState<ComplianceEvidence[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [search, setSearch] = useUrlText("q");
  const [includeArchived, setIncludeArchived] = useUrlFlag("archived");
  const [creating, setCreating] = useState(false);
  const mayCreate = useMayCreateRecord({ projectId }, "compliance_evidence");
  const tagFilter = useTagFilter();
  const viewMode = useViewMode("compliance.evidence", "list");

  async function reload() {
    try {
      setEvidence(await complianceApi.listEvidence(projectId, tagFilter.listFilters));
      setLoadError(null);
    } catch (err) {
      setLoadError(toErrorMessage(err, "Could not load evidence."));
    }
  }

  useLoadOnChange(reload, [projectId, tagFilter.query]);

  /** The list's filters by the names its export takes; the server applies the same rules the page does. */
  function filterParams(): URLSearchParams {
    const params = new URLSearchParams();
    if (search) params.set("search", search);
    if (includeArchived) params.set("include_archived", "true");
    addSharedListFilters(params, tagFilter);
    return addSortParams(params, listSort.sort);
  }

  /** Attaches the form's files to the evidence just created. A refusal leaves the evidence and says which part failed. */
  async function attachFiles(created: ComplianceEvidence, files: File[]) {
    try {
      for (const file of files) await complianceApi.uploadEvidenceAttachment(projectId, created.id, file);
      announceCreated("Evidence", created, files.length > 0 ? "created and file(s) attached" : "created");
    } catch (err) {
      announceCreated("Evidence", created, "created");
      showToast(`The evidence was created without its files. ${toErrorMessage(err, "They could not be attached.")}`, "error");
    }
  }

  const listSort = useListSort("compliance_evidence", EVIDENCE_SORT_KEYS, "code");
  const sortedRows = sortRows(evidence ?? NO_EVIDENCE, listSort.sort, EVIDENCE_SORT_VALUES);
  const columns: DirectoryColumn<ComplianceEvidence>[] = [
    { key: "title", label: "Title", sortable: true, render: (e) => e.title },
    { key: "code", label: "Code", sortable: true, render: (e) => <RecordCode code={e.unique_code} /> },
    { key: "issuing_organisation", label: "Issuing organisation", sortable: true, optional: true, render: (e) => e.issuing_organisation ?? "—" },
    { key: "expiry_date", label: "Expiry", sortable: true, optional: true, render: (e) => e.expiry_date ?? "—" },
    { key: "validity", label: "Validity", sortable: true, optional: true, render: (e) => COMPLIANCE_EVIDENCE_VALIDITY_STATE_LABEL[e.validity_state] },
    { key: "status", label: "Status", sortable: true, render: (e) => (e.is_ended ? "Withdrawn" : "Active") },
  ];

  const shown = useOptionalColumns("compliance_evidence", columns, {
    empty: usePageListEmpty(evidence),
    records: { projectId, artefactType: "compliance_evidence", rows: evidence, rowId: (e) => e.id },
  });

  if (loadError) return <div style={{ color: "var(--color-danger)" }}>{loadError}</div>;
  if (evidence === null) return <Spinner />;

  const filtered = sortedRows
    .filter((e) => includeArchived || !e.is_ended)
    .filter((e) => !search || `${e.unique_code} ${e.title}`.toLowerCase().includes(search.toLowerCase()));

  return (
    <div className="stack">
      <ListPageLayout
        {...frame}
        columnChooser={shown.chooser}
        records={{ projectId, recordType: "compliance_evidence", filters: filterParams().toString(), onImported: reload }}
        actions={mayCreate && <button type="button" className="btn btn-primary" onClick={() => setCreating(true)}>Add evidence</button>}
        filter={
          <FilterPanel
            sectionKey="compliance.evidence" total={evidence.length} matching={filtered.length}
            search={search} onSearchChange={setSearch} searchPlaceholder="Search evidence…" searchAriaLabel="Search evidence"
          >
            <SortField list={listSort} columns={columns} titleKey="title" />
            <FilterCheckbox label="Show ended" checked={includeArchived} onChange={setIncludeArchived} />
            <TagFilterField projectId={projectId} artefactType="compliance_evidence" filter={tagFilter} />
          </FilterPanel>
        }
      >
        <RecordList
          view={viewMode} tile={{ name: (e) => e.title }}
          ariaLabel="Compliance evidence"
          columns={shown.columns}
          rows={filtered}
          sort={listSort.sort}
          onSort={listSort.onHeaderSort}
          rowKey={(e) => e.id}
          placements={{ projectId, artefactType: "compliance_evidence", rowId: (e) => e.id }}
          rowHref={(e) => evidencePath(projectId, e.id)}
          emptyState={
            <p className="text-muted">
              {evidence.length === 0 && !tagFilter.query ? "No evidence recorded for this project yet." : "No evidence matches these filters."}
            </p>
          }
        />
      </ListPageLayout>

      {creating && (
        <EvidenceFormModal
          projectId={projectId}
          onCancel={() => setCreating(false)}
          onSave={async (values, files, quickLinks, tags) => {
            try {
              const created = await complianceApi.createEvidence(projectId, values);
              setCreating(false);
              await attachFiles(created, files);
              await commitQuickLinks(created.id, quickLinks);
              await commitTags(created.id, tags);
              await reload();
            } catch (err) {
              showToast(toErrorMessage(err, "Could not create evidence."), "error");
            }
          }}
        />
      )}
    </div>
  );
}
