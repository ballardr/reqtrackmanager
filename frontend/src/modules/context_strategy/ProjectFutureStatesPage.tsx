/**
 * Module: modules/context_strategy/ProjectFutureStatesPage
 *
 * The project-scoped Future State list route, mounted at `/projects/:projectId/modules/context_strategy/future-states`
 * (`module.ts`, the module's second nav-rail entry). It has `ProjectStrategiesPage.tsx`'s `DirectoryTable`,
 * `FilterPanel` and "New X" `Modal` shape, without a priority filter (no `priority` field) or a target-date column
 * (shown on the detail page).
 *
 * Filters can be pre-set from the URL (a report figure links here, e.g. `?roadmap=1&target_passed=1`): `status`,
 * `roadmap=1` (still expected to arrive), `target_passed=1` (target date passed while not Active) and `no_measures=1`.
 * They only seed the state; each is a visible filter control.
 */
import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";

import type { Project } from "../../api/types";
import { api } from "../../api/client";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { FilterCheckbox, FilterPanel } from "../../components/FilterPanel";
import { FilterSelect } from "../../components/FilterSelect";
import { useNavGroupTabs } from "../../hooks/useNavGroupTabs";
import { ListPageLayout } from "../../components/ListPageLayout";
import { ScopedRecordCode } from "../../components/ScopedRecordCode";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage } from "../../context/ToastContext";
import { FUTURE_STATE_SORT_KEYS, FUTURE_STATE_SORT_VALUES } from "./contextStrategySort";
import { projectFutureStateApi } from "./api";
import { FutureStateFormModal } from "./FutureStateFormModal";
import { FUTURE_STATE_ROADMAP_STATUSES, FUTURE_STATE_STATUS_LABEL, FUTURE_STATE_STATUS_TONE } from "./types";
import type { FutureState, FutureStateFieldValues, FutureStateStatus } from "./types";
import { Badge } from "../../components/Badge";
import { useCommitQuickLinks } from "../../hooks/useCommitQuickLinks";
import { useCommitTags } from "../../hooks/useCommitTags";
import { useCreatedToast } from "../../hooks/useCreatedToast";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useUrlChoice, useUrlFlag, useUrlText } from "../../hooks/useUrlFilter";
import { addSortParams, useListSort } from "../../hooks/useListSort";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { SortField } from "../../components/SortField";
import { sortRows } from "../../utils/sortRows";
import { rowProjectId } from "../../api/projectScope";
import { ProjectScopeFilter } from "../../components/ProjectScopeFilter";
import { ProjectScopeLabel } from "../../components/ProjectScopeLabel";
import { useProjectScope } from "../../hooks/useProjectScope";
import { localToday } from "../../utils/localDate";
import { useTagFilter } from "../../hooks/useTagFilter";
import { TagFilterField } from "../../components/TagFilterField";
import { addSharedListFilters } from "../../utils/listFilterParams";
import { useStrings } from "../../context/TerminologyContext";
import { labelOptions } from "../../utils/labelOptions";
import { LEGACY_STATUS_PARAMS } from "../../utils/legacyStatus";

export function ProjectFutureStatesPage() {
  const strings = useStrings();
  const { projectId } = useParams<{ projectId: string }>();
  const groupTabs = useNavGroupTabs(projectId ?? "");
  const navigate = useNavigate();
  const commitQuickLinks = useCommitQuickLinks(projectId ?? "", "future_state");
  const commitTags = useCommitTags(projectId ?? "", "future_state");
  const announceCreated = useCreatedToast(projectId ?? "", "future_state");
  const [project, setProject] = useState<Project | null>(null);
  const [futureStates, setFutureStates] = useState<FutureState[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  // Filters live in the URL so the list comes back as it was left after a visit to a record.
  const [search, setSearch] = useUrlText("q");
  const [statusFilter, setStatusFilter] = useUrlChoice("status", Object.keys(FUTURE_STATE_STATUS_LABEL) as FutureStateStatus[], LEGACY_STATUS_PARAMS);
  const [includeArchived, setIncludeArchived] = useUrlFlag("archived");
  const listSort = useListSort("future_states", FUTURE_STATE_SORT_KEYS, "code");
  const tagFilter = useTagFilter();
  const projectScope = useProjectScope(projectId);
  const [roadmapOnly, setRoadmapOnly] = useUrlFlag("roadmap");
  const [targetPassedOnly, setTargetPassedOnly] = useUrlFlag("target_passed");
  const [noMeasuresOnly, setNoMeasuresOnly] = useUrlFlag("no_measures");

  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  async function reloadFutureStates() {
    if (!projectId) return;
    try {
      setFutureStates(await projectFutureStateApi.list(projectId, { include_archived: includeArchived, ...tagFilter.listFilters, project_scope: projectScope.scope }));
      setLoadError(null);
    } catch (err) {
      setLoadError(toErrorMessage(err, "The Context & Strategy module is not enabled for this project's organisation, or you do not have access to it."));
    }
  }

  useEffect(() => {
    if (!projectId) return;
    api.get<Project>(`/api/v1/projects/${projectId}`).then(setProject);
  }, [projectId]);

  useLoadOnChange(reloadFutureStates, [projectId, includeArchived, tagFilter.query, projectScope.scope]);

  /** The list's filters by the names its export takes; the server applies the same rules the page does. */
  function filterParams(): URLSearchParams {
    const params = new URLSearchParams();
    if (statusFilter) params.set("status", statusFilter);
    if (search) params.set("search", search);
    if (includeArchived) params.set("include_archived", "true");
    if (roadmapOnly) params.set("roadmap_only", "true");
    if (targetPassedOnly) params.set("target_passed_only", "true");
    if (noMeasuresOnly) params.set("no_measures_only", "true");
    addSharedListFilters(params, tagFilter, projectScope);
    addSortParams(params, listSort.sort);
    return params;
  }

  const columns: DirectoryColumn<FutureState>[] = [
    { key: "title", label: "Title", sortable: true, render: (fs) => <>{fs.title}<ProjectScopeLabel row={fs} /></> },
    { key: "code", label: "Code", sortable: true, render: (fs) => <span className="text-muted"><ScopedRecordCode record={fs} /></span> },
    {
      key: "status", label: "Status", sortable: true,
      render: (fs) => <Badge tone={FUTURE_STATE_STATUS_TONE[fs.status]}>{FUTURE_STATE_STATUS_LABEL[fs.status]}</Badge>,
    },
    { key: "target_date", label: "Target date", sortable: true, optional: true, render: (fs) => fs.target_date ?? "—" },
    { key: "version", label: "Version", sortable: true, optional: true, defaultHidden: true, render: (fs) => `v${fs.version_number}` },
  ];

  const shown = useOptionalColumns("context_future_states", columns, { projectId, artefactType: "future_state", rows: futureStates, rowId: (f) => f.id });

  if (!projectId) return null;
  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (futureStates === null || project === null) return <Spinner />;

  const today = localToday(); // the person's own day, as the export's filter reads it
  const filtered = futureStates.filter((fs) => {
    if (roadmapOnly && !FUTURE_STATE_ROADMAP_STATUSES.includes(fs.status)) return false;
    if (targetPassedOnly && !(fs.target_date !== null && fs.target_date < today && fs.status !== "active")) return false;
    if (noMeasuresOnly && fs.success_measures.trim() !== "") return false;
    if (statusFilter && fs.status !== statusFilter) return false;
    if (search && !`${fs.unique_code} ${fs.title}`.toLowerCase().includes(search.toLowerCase())) return false;
    return true;
  });

  return (
    <div className="container stack">
      <ListPageLayout
        title="Future states"
        columnChooser={shown.chooser}
        tabs={groupTabs.tabs}
        contentProps={groupTabs.contentProps}
        records={{ projectId, recordType: "future_state", filters: filterParams().toString(), onImported: reloadFutureStates }}
        actions={
          <button className="btn btn-primary" style={{ alignSelf: "flex-start" }} onClick={() => setCreating(true)}>
            New Future State
          </button>
        }
        filter={
          <FilterPanel
            sectionKey="context_strategy.futureStates.list" total={filtered.length}
            search={search} onSearchChange={setSearch} searchPlaceholder="Search Future State…" searchAriaLabel="Search Future State"
          >
            <FilterSelect
              label={strings.filters.status}
              value={statusFilter}
              onChange={setStatusFilter}
              allLabel="All statuses"
              options={labelOptions(FUTURE_STATE_STATUS_LABEL)}
            />
            <FilterCheckbox label="On the roadmap only" checked={roadmapOnly} onChange={setRoadmapOnly} />
            <FilterCheckbox label="Target date passed" checked={targetPassedOnly} onChange={setTargetPassedOnly} />
            <FilterCheckbox label="Without success measures" checked={noMeasuresOnly} onChange={setNoMeasuresOnly} />
            <ProjectScopeFilter scope={projectScope} />
            {projectId && <TagFilterField projectId={projectId} artefactType="future_state" filter={tagFilter} />}
            <SortField list={listSort} columns={columns} codeKey="code" titleKey="title" />
            <FilterCheckbox label="Show archived" checked={includeArchived} onChange={setIncludeArchived} />
          </FilterPanel>
        }
      >
        <DirectoryTable
          ariaLabel="Future states"
          columns={shown.columns}
          rows={sortRows(filtered, listSort.sort, FUTURE_STATE_SORT_VALUES)}
          sort={listSort.sort}
          onSort={listSort.onHeaderSort}
          rowKey={(fs) => fs.id}
          placements={{ projectId, artefactType: "future_state", rowId: (fs) => fs.id }}
          onRowClick={(fs) => navigate(`/projects/${rowProjectId(fs, projectId)}/modules/context_strategy/future-states/${fs.id}`)}
          emptyState={<p className="text-muted">No Future State recorded for this project yet.</p>}
        />
      </ListPageLayout>

      {creating && (
        <FutureStateFormModal
          scopeLabel="project"
          projectId={projectId}
          error={createError}
          onCancel={() => { setCreating(false); setCreateError(null); }}
          onSave={async (values: FutureStateFieldValues, quickLinks, tags) => {
            setCreateError(null);
            try {
              const created = await projectFutureStateApi.create(projectId, values);
              announceCreated("Future State", created);
              setCreating(false);
              await commitQuickLinks(created.id, quickLinks);
              await commitTags(created.id, tags);
              await reloadFutureStates();
            } catch (err) {
              setCreateError(toErrorMessage(err, "Could not create Future State."));
            }
          }}
        />
      )}
    </div>
  );
}
