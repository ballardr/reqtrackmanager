/**
 * Module: modules/decisions/comparisons/ProjectComparisonsPage
 *
 * The project's options comparisons as a list (`/projects/:projectId/modules/decisions/comparisons`), in the same page group
 * and with the same filters, columns, sort, tiles, export and import as the Decisions list beside it.
 *
 * Responsibilities: read the comparisons the filters ask for, offer "New comparison" and open a row's own page.
 *
 * Design decisions:
 * - The list opens on comparisons still being worked on ("Open only" is ticked and visible), as Decisions does.
 * - The server applies every filter except "Open only", so the export, which takes the same names, holds the same rows.
 * - "New comparison" is offered to a person who may create one (`useMayCreateRecord`); reading the list needs less.
 *
 * External dependencies: `ListPageLayout`, `RecordList`, `ComparisonFormModal`, `api`.
 */
import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";

import { rowProjectId } from "../../../api/projectScope";
import { Badge } from "../../../components/Badge";
import type { DirectoryColumn } from "../../../components/DirectoryTable";
import { FilterCheckbox, FilterPanel } from "../../../components/FilterPanel";
import { FilterSelect } from "../../../components/FilterSelect";
import { ListPageLayout } from "../../../components/ListPageLayout";
import { PrincipalBadge } from "../../../components/PrincipalBadge";
import { ProjectScopeFilter } from "../../../components/ProjectScopeFilter";
import { ProjectScopeLabel } from "../../../components/ProjectScopeLabel";
import { RecordCode } from "../../../components/RecordCode";
import { RecordList } from "../../../components/RecordList";
import { SortField } from "../../../components/SortField";
import { Spinner } from "../../../components/Spinner";
import { TagFilterField } from "../../../components/TagFilterField";
import { useViewMode } from "../../../components/ViewToggle";
import { useAuth } from "../../../context/AuthContext";
import { useStrings } from "../../../context/TerminologyContext";
import { toErrorMessage } from "../../../context/ToastContext";
import { useCommitQuickLinks } from "../../../hooks/useCommitQuickLinks";
import { useCommitTags } from "../../../hooks/useCommitTags";
import { useCreatedToast } from "../../../hooks/useCreatedToast";
import { useInitialSearchParams } from "../../../hooks/useInitialSearchParams";
import { addSortParams, TIME_SORT_KEYS, useListSort } from "../../../hooks/useListSort";
import { useLoadOnChange } from "../../../hooks/useLoadOnChange";
import { useMayCreateRecord } from "../../../hooks/useMayCreateRecord";
import { useNavGroupTabs } from "../../../hooks/useNavGroupTabs";
import { useOpenOnly } from "../../../hooks/useOpenOnly";
import { useOptionalColumns } from "../../../hooks/useOptionalColumns";
import { usePageListEmpty } from "../../../hooks/usePageListEmpty";
import { useProjectPeople } from "../../../hooks/useProjectPeople";
import { useProjectScope } from "../../../hooks/useProjectScope";
import { useTagFilter } from "../../../hooks/useTagFilter";
import { useUrlChoice, useUrlFlag, useUrlText } from "../../../hooks/useUrlFilter";
import { labelOptions } from "../../../utils/labelOptions";
import { addSharedListFilters } from "../../../utils/listFilterParams";
import { sortRows, TIME_SORT_VALUES } from "../../../utils/sortRows";
import * as comparisonsApi from "./api";
import { ComparisonFormModal } from "./ComparisonFormModal";
import { COMPARISON_OPEN_STATUSES, COMPARISON_STATUS_LABEL, COMPARISON_STATUS_TONE } from "./types";
import type { Comparison, ComparisonStatus, ComparisonTypeEntry } from "./types";

const SORT_KEYS = ["unique_code", "title", "type", "status", "owner", "due_date", ...TIME_SORT_KEYS] as const;
const STATUSES = Object.keys(COMPARISON_STATUS_LABEL) as ComparisonStatus[];

/** The options comparisons of the project in the address. */
export function ProjectComparisonsPage() {
  const strings = useStrings();
  const { projectId = "" } = useParams<{ projectId: string }>();
  const groupTabs = useNavGroupTabs(projectId);
  const { user } = useAuth();
  const { project, orgUsers } = useProjectPeople(projectId);
  const commitQuickLinks = useCommitQuickLinks(projectId, "options_comparison");
  const commitTags = useCommitTags(projectId, "options_comparison");
  const announceCreated = useCreatedToast(projectId, "options_comparison");
  const mayCreate = useMayCreateRecord({ projectId }, "options_comparison");
  const initial = useInitialSearchParams();
  const [types, setTypes] = useState<ComparisonTypeEntry[]>([]);
  const [comparisons, setComparisons] = useState<Comparison[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [search, setSearch] = useUrlText("q");
  const [statusFilter, setStatusFilter] = useUrlChoice("status", STATUSES);
  const [openOnly, setOpenOnly] = useOpenOnly(initial, STATUSES);
  const [typeFilter, setTypeFilter] = useUrlText("type");
  const [overdueOnly, setOverdueOnly] = useUrlFlag("overdue");
  const [ownedByMe, setOwnedByMe] = useUrlFlag("mine");
  const [includeArchived, setIncludeArchived] = useUrlFlag("archived");
  const listSort = useListSort("options_comparisons", SORT_KEYS, "unique_code");
  const viewMode = useViewMode("options_comparisons", "list");
  const tagFilter = useTagFilter();
  const projectScope = useProjectScope(projectId);

  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  async function reload() {
    if (!projectId) return;
    try {
      setComparisons(await comparisonsApi.listComparisons(projectId, {
        search: search || undefined, status: statusFilter || undefined, comparison_type_id: typeFilter || undefined,
        overdue: overdueOnly, owner_mine: ownedByMe, include_archived: includeArchived,
        ...tagFilter.listFilters, project_scope: projectScope.scope,
      }));
      setLoadError(null);
    } catch (err) {
      setLoadError(toErrorMessage(err, "Options comparisons are not enabled for this project, or you do not have access to them."));
    }
  }

  useEffect(() => {
    let live = true;
    if (projectId) {
      comparisonsApi.listComparisonTypes(projectId).then((rows) => { if (live) setTypes(rows); }).catch(() => { if (live) setTypes([]); });
    }
    return () => { live = false; };
  }, [projectId]);

  useLoadOnChange(reload, [projectId, search, statusFilter, typeFilter, overdueOnly, ownedByMe, includeArchived, tagFilter.query, projectScope.scope]);

  /** The list's filters by the names its export takes. */
  function filterParams(): URLSearchParams {
    const params = new URLSearchParams();
    if (statusFilter) params.set("status", statusFilter);
    if (typeFilter) params.set("type", typeFilter);
    if (search) params.set("search", search);
    if (includeArchived) params.set("include_archived", "true");
    if (ownedByMe) params.set("mine", "true");
    if (overdueOnly) params.set("overdue", "true");
    if (openOnly) params.set("open_only", "true");
    addSharedListFilters(params, tagFilter, projectScope);
    addSortParams(params, listSort.sort);
    return params;
  }

  const columns: DirectoryColumn<Comparison>[] = [
    { key: "unique_code", label: "Code", sortable: true, render: (c) => <RecordCode code={c.unique_code} ownerProjectCode={c.from_project_code} /> },
    { key: "title", label: "Title", sortable: true, render: (c) => <>{c.title}<ProjectScopeLabel row={c} /></> },
    { key: "type", label: "Type", sortable: true, optional: true, render: (c) => c.comparison_type_name ?? "—" },
    {
      key: "status", label: "Status", sortable: true,
      render: (c) => <Badge tone={COMPARISON_STATUS_TONE[c.status]}>{COMPARISON_STATUS_LABEL[c.status]}</Badge>,
    },
    { key: "owner", label: "Owner", sortable: true, optional: true, render: (c) => <PrincipalBadge principal={c.owner} /> },
    {
      key: "due_date", label: "Due date", sortable: true, optional: true,
      render: (c) => c.due_date
        ? <span><span className="directory-table-date">{c.due_date}</span>{c.is_overdue && <> <Badge tone="danger">Overdue</Badge></>}</span>
        : "—",
    },
  ];

  const shown = useOptionalColumns("options_comparisons_list", columns, {
    empty: usePageListEmpty(comparisons),
    records: { projectId, artefactType: "options_comparison", rows: comparisons, rowId: (c) => c.id },
  });

  if (!projectId) return null;
  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (comparisons === null) return <Spinner />;

  const rows = openOnly ? comparisons.filter((c) => COMPARISON_OPEN_STATUSES.includes(c.status)) : comparisons;
  const sorted = sortRows(rows, listSort.sort, {
    ...TIME_SORT_VALUES,
    unique_code: (c) => c.unique_code,
    title: (c) => c.title,
    type: (c) => c.comparison_type_name,
    status: (c) => COMPARISON_STATUS_LABEL[c.status],
    owner: (c) => c.owner.label,
    due_date: (c) => c.due_date,
  });
  const filtered = Boolean(search || statusFilter || typeFilter || overdueOnly || ownedByMe || tagFilter.query);

  return (
    <div className="stack">
      <ListPageLayout
        title="Options comparisons"
        columnChooser={shown.chooser}
        tabs={groupTabs.tabs}
        contentProps={groupTabs.contentProps}
        records={{ projectId, recordType: "options_comparison", filters: filterParams().toString(), onImported: reload }}
        actions={mayCreate && (
          <button type="button" className="btn btn-primary" style={{ alignSelf: "flex-start" }} disabled={project === null} onClick={() => setCreating(true)}>
            New comparison
          </button>
        )}
        filter={
          <FilterPanel
            sectionKey="options_comparisons.list" total={rows.length}
            search={search} onSearchChange={setSearch} searchPlaceholder="Search comparisons…" searchAriaLabel="Search comparisons"
          >
            <FilterSelect
              label={strings.filters.status} value={statusFilter} onChange={setStatusFilter} allLabel="All statuses"
              options={labelOptions(COMPARISON_STATUS_LABEL)}
            />
            <FilterSelect
              label="Comparison type" value={typeFilter} onChange={setTypeFilter} allLabel="All types"
              options={types.map((t) => ({ value: t.id, label: t.name }))}
            />
            <FilterCheckbox label="Open only" checked={openOnly} onChange={setOpenOnly} />
            <FilterCheckbox label="Overdue" checked={overdueOnly} onChange={setOverdueOnly} />
            <FilterCheckbox label="Owned by me or my groups" checked={ownedByMe} onChange={setOwnedByMe} />
            <ProjectScopeFilter scope={projectScope} />
            <TagFilterField projectId={projectId} artefactType="options_comparison" filter={tagFilter} />
            <SortField list={listSort} columns={columns} codeKey="unique_code" />
            <FilterCheckbox label="Show ended" checked={includeArchived} onChange={setIncludeArchived} />
          </FilterPanel>
        }
      >
        <RecordList
          view={viewMode} tile={{ name: (c) => c.title, extra: (c) => <ProjectScopeLabel row={c} /> }}
          ariaLabel="Options comparisons"
          columns={shown.columns}
          rows={sorted}
          sort={listSort.sort}
          onSort={listSort.onHeaderSort}
          rowKey={(c) => c.id}
          placements={{ projectId, artefactType: "options_comparison", rowId: (c) => c.id }}
          rowHref={(c) => `/projects/${rowProjectId(c, projectId)}/modules/decisions/comparisons/${c.id}`}
          emptyState={
            <p className="text-muted">
              {openOnly && comparisons.length > 0
                ? "No open comparisons. Untick Open only to include concluded and approved ones."
                : filtered
                  ? "No comparisons match these filters."
                  : "No options comparisons recorded for this project yet."}
            </p>
          }
        />
      </ListPageLayout>

      {creating && project && (
        <ComparisonFormModal
          types={types} orgUsers={orgUsers ?? []} organizationId={project.organization_id} projectId={projectId}
          currentUserId={user?.id} error={createError}
          onCancel={() => { setCreating(false); setCreateError(null); }}
          onCreate={async (values, quickLinks, tags) => {
            setCreateError(null);
            try {
              const created = await comparisonsApi.createComparison(projectId, values);
              announceCreated("Comparison", created);
              setCreating(false);
              await commitQuickLinks(created.id, quickLinks);
              await commitTags(created.id, tags);
              await reload();
            } catch (err) {
              setCreateError(toErrorMessage(err, "Could not create the comparison."));
            }
          }}
        />
      )}
    </div>
  );
}
