/**
 * Module: modules/context_strategy/ProjectStrategiesPage
 *
 * The project-scoped Strategy list route, mounted at `/projects/:projectId/modules/context_strategy/strategies`
 * (`module.ts`, one of the four top-level nav-rail entries): a `DirectoryTable`, `FilterPanel` and "New X" `Modal`.
 * A row click navigates straight to `StrategyDetailPage.tsx`.
 *
 * Filters can be pre-set from the URL (a report figure links here, e.g. `?type=future_state&roadmap=1&target_passed=1`):
 * `type` (a type's key, `strategyTypeKey`), `status`, `roadmap=1` (still expected to arrive), `target_passed=1` (target
 * date passed while not Active) and `no_measures=1`. They only seed the state; each is a visible filter control.
 */
import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";

import type { Project } from "../../api/types";
import { api } from "../../api/client";
import type { DirectoryColumn } from "../../components/DirectoryTable";
import { RecordList } from "../../components/RecordList";
import { useViewMode } from "../../components/ViewToggle";
import { FilterCheckbox, FilterPanel } from "../../components/FilterPanel";
import { FilterSelect } from "../../components/FilterSelect";
import { useNavGroupTabs } from "../../hooks/useNavGroupTabs";
import { ListPageLayout } from "../../components/ListPageLayout";
import { ScopedRecordCode } from "../../components/ScopedRecordCode";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage } from "../../context/ToastContext";
import { STRATEGY_SORT_KEYS, STRATEGY_SORT_VALUES } from "./contextStrategySort";
import { projectStrategyApi } from "./api";
import { StrategyFormModal } from "./StrategyFormModal";
import { FUTURE_STATE_ROADMAP_STATUSES, STRATEGY_PRIORITY_LABEL, STRATEGY_STATUS_LABEL, STRATEGY_STATUS_TONE } from "./types";
import { strategyTypeKey, useStrategyTypeChoices } from "./strategyTypes";
import { localToday } from "../../utils/localDate";
import type { Strategy, StrategyFieldValues, StrategyPriority, StrategyStatus } from "./types";
import { Badge } from "../../components/Badge";
import { useCommitQuickLinks } from "../../hooks/useCommitQuickLinks";
import { useCommitTags } from "../../hooks/useCommitTags";
import { useCreatedToast } from "../../hooks/useCreatedToast";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useMayCreateRecord } from "../../hooks/useMayCreateRecord";
import { useUrlChoice, useUrlFlag, useUrlText } from "../../hooks/useUrlFilter";
import { addSortParams, useListSort } from "../../hooks/useListSort";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { usePageListEmpty } from "../../hooks/usePageListEmpty";
import { SortField } from "../../components/SortField";
import { sortRows } from "../../utils/sortRows";
import { rowProjectId } from "../../api/projectScope";
import { ProjectScopeFilter } from "../../components/ProjectScopeFilter";
import { ProjectScopeLabel } from "../../components/ProjectScopeLabel";
import { useProjectScope } from "../../hooks/useProjectScope";
import { useTagFilter } from "../../hooks/useTagFilter";
import { TagFilterField } from "../../components/TagFilterField";
import { addSharedListFilters } from "../../utils/listFilterParams";
import { useStrings } from "../../context/TerminologyContext";
import { labelOptions } from "../../utils/labelOptions";
import { LEGACY_STATUS_PARAMS } from "../../utils/legacyStatus";
import { showsEnded } from "../../utils/endedFilter";

export function ProjectStrategiesPage() {
  const strings = useStrings();
  const { projectId } = useParams<{ projectId: string }>();
  const groupTabs = useNavGroupTabs(projectId ?? "");
  const navigate = useNavigate();
  const commitQuickLinks = useCommitQuickLinks(projectId ?? "", "strategy");
  const commitTags = useCommitTags(projectId ?? "", "strategy");
  const announceCreated = useCreatedToast(projectId ?? "", "strategy");
  const [project, setProject] = useState<Project | null>(null);
  const [strategies, setStrategies] = useState<Strategy[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  // Filters live in the URL so the list comes back as it was left after a visit to a record.
  const [search, setSearch] = useUrlText("q");
  const [statusFilter, setStatusFilter] = useUrlChoice("status", Object.keys(STRATEGY_STATUS_LABEL) as StrategyStatus[], LEGACY_STATUS_PARAMS);
  const [priorityFilter, setPriorityFilter] = useUrlChoice("priority", Object.keys(STRATEGY_PRIORITY_LABEL) as StrategyPriority[]);
  const [typeFilter, setTypeFilter] = useUrlText("type");
  const [roadmapOnly, setRoadmapOnly] = useUrlFlag("roadmap");
  const [targetPassedOnly, setTargetPassedOnly] = useUrlFlag("target_passed");
  const [noMeasuresOnly, setNoMeasuresOnly] = useUrlFlag("no_measures");
  const typeChoices = useStrategyTypeChoices({ projectId });
  const [includeArchived, setIncludeArchived] = useUrlFlag("archived");
  const listEnded = showsEnded(includeArchived, statusFilter);
  const listSort = useListSort("strategies", STRATEGY_SORT_KEYS, "code");
  const viewMode = useViewMode("context_strategy.strategies", "list");
  const tagFilter = useTagFilter();
  const projectScope = useProjectScope(projectId);

  const [creating, setCreating] = useState(false);
  const mayCreate = useMayCreateRecord({ projectId }, "strategy");
  const [createError, setCreateError] = useState<string | null>(null);

  async function reloadStrategies() {
    if (!projectId) return;
    try {
      setStrategies(await projectStrategyApi.list(projectId, { include_archived: listEnded, ...tagFilter.listFilters, project_scope: projectScope.scope }));
      setLoadError(null);
    } catch (err) {
      setLoadError(toErrorMessage(err, "The Context & Strategy module is not enabled for this project's organisation, or you do not have access to it."));
    }
  }

  useEffect(() => {
    if (!projectId) return;
    api.get<Project>(`/api/v1/projects/${projectId}`).then(setProject);
  }, [projectId]);

  useLoadOnChange(reloadStrategies, [projectId, listEnded, tagFilter.query, projectScope.scope]);

  /** The list's filters by the names its export takes; the server applies the same rules the page does. */
  function filterParams(): URLSearchParams {
    const params = new URLSearchParams();
    if (statusFilter) params.set("status", statusFilter);
    if (priorityFilter) params.set("priority", priorityFilter);
    if (typeFilter) params.set("type", typeFilter);
    if (roadmapOnly) params.set("roadmap_only", "true");
    if (targetPassedOnly) params.set("target_passed_only", "true");
    if (noMeasuresOnly) params.set("no_measures_only", "true");
    if (search) params.set("search", search);
    if (includeArchived) params.set("include_archived", "true");
    addSharedListFilters(params, tagFilter, projectScope);
    addSortParams(params, listSort.sort);
    return params;
  }

  const columns: DirectoryColumn<Strategy>[] = [
    { key: "title", label: "Title", sortable: true, render: (s) => <>{s.title}<ProjectScopeLabel row={s} /></> },
    { key: "code", label: "Code", sortable: true, render: (s) => <span className="text-muted"><ScopedRecordCode record={s} /></span> },
    { key: "type", label: "Type", sortable: true, optional: true, render: (s) => s.strategy_type_name ?? "—" },
    { key: "priority", label: "Priority", sortable: true, optional: true, render: (s) => STRATEGY_PRIORITY_LABEL[s.priority] },
    {
      key: "status", label: "Status", sortable: true,
      render: (s) => <Badge tone={STRATEGY_STATUS_TONE[s.status]}>{STRATEGY_STATUS_LABEL[s.status]}</Badge>,
    },
    { key: "target_date", label: "Target date", sortable: true, optional: true, render: (s) => s.target_date ?? "—" },
    { key: "version", label: "Version", sortable: true, optional: true, defaultHidden: true, render: (s) => `v${s.version_number}` },
  ];

  const shown = useOptionalColumns("context_strategies", columns, { empty: usePageListEmpty(strategies), records: { projectId, artefactType: "strategy", rows: strategies, rowId: (s) => s.id } });

  if (!projectId) return null;
  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (strategies === null || project === null) return <Spinner />;

  const today = localToday(); // the person's own day, as the export's filter reads it
  const typeNames = [...new Set([...typeChoices.names, ...strategies.map((s) => s.strategy_type_name ?? "")])].filter((n) => n !== "");
  const filtered = strategies.filter((s) => {
    if (typeFilter && strategyTypeKey(s.strategy_type_name ?? "") !== typeFilter) return false;
    if (roadmapOnly && !FUTURE_STATE_ROADMAP_STATUSES.includes(s.status)) return false;
    if (targetPassedOnly && !(s.target_date !== null && s.target_date < today && s.status !== "active")) return false;
    if (noMeasuresOnly && s.measures_of_success.trim() !== "") return false;
    if (statusFilter && s.status !== statusFilter) return false;
    if (priorityFilter && s.priority !== priorityFilter) return false;
    if (search && !`${s.unique_code} ${s.title}`.toLowerCase().includes(search.toLowerCase())) return false;
    return true;
  });

  return (
    <div className="stack">
      <ListPageLayout
        title="Strategies"
        columnChooser={shown.chooser}
        tabs={groupTabs.tabs}
        contentProps={groupTabs.contentProps}
        records={{ projectId, recordType: "strategy", filters: filterParams().toString(), onImported: reloadStrategies }}
        actions={mayCreate && (
          <button className="btn btn-primary" style={{ alignSelf: "flex-start" }} onClick={() => setCreating(true)}>
            New Strategy
          </button>
        )}
        filter={
          <FilterPanel
            sectionKey="context_strategy.strategies.list" total={filtered.length}
            search={search} onSearchChange={setSearch} searchPlaceholder="Search Strategy…" searchAriaLabel="Search Strategy"
          >
            <FilterSelect
              label="Type"
              value={typeFilter}
              onChange={setTypeFilter}
              allLabel="All types"
              options={typeNames.map((name) => ({ value: strategyTypeKey(name), label: name }))}
              help="Shows only the Strategies of one type, such as the Future states."
            />
            <FilterSelect
              label={strings.filters.status}
              value={statusFilter}
              onChange={setStatusFilter}
              allLabel="All statuses"
              options={labelOptions(STRATEGY_STATUS_LABEL)}
            />
            <FilterSelect
              label={strings.filters.priority}
              value={priorityFilter}
              onChange={setPriorityFilter}
              allLabel="All priorities"
              options={labelOptions(STRATEGY_PRIORITY_LABEL)}
            />
            <FilterCheckbox label="On the roadmap only" checked={roadmapOnly} onChange={setRoadmapOnly} />
            <FilterCheckbox label="Target date passed" checked={targetPassedOnly} onChange={setTargetPassedOnly} />
            <FilterCheckbox label="Without measures of success" checked={noMeasuresOnly} onChange={setNoMeasuresOnly} />
            <ProjectScopeFilter scope={projectScope} />
            {projectId && <TagFilterField projectId={projectId} artefactType="strategy" filter={tagFilter} />}
            <SortField list={listSort} columns={columns} codeKey="code" titleKey="title" />
            <FilterCheckbox label="Show ended" checked={includeArchived} onChange={setIncludeArchived} />
          </FilterPanel>
        }
      >
        <RecordList
          view={viewMode} tile={{ name: (s) => s.title, extra: (s) => <ProjectScopeLabel row={s} /> }}
          ariaLabel="Strategies"
          columns={shown.columns}
          rows={sortRows(filtered, listSort.sort, STRATEGY_SORT_VALUES)}
          sort={listSort.sort}
          onSort={listSort.onHeaderSort}
          rowKey={(s) => s.id}
          placements={{ projectId, artefactType: "strategy", rowId: (s) => s.id }}
          onRowClick={(s) => navigate(`/projects/${rowProjectId(s, projectId)}/modules/context_strategy/strategies/${s.id}`)}
          emptyState={<p className="text-muted">No Strategy recorded for this project yet.</p>}
        />
      </ListPageLayout>

      {creating && (
        <StrategyFormModal
          scopeLabel="project"
          projectId={projectId}
          types={typeChoices.choices}
          error={createError}
          onCancel={() => { setCreating(false); setCreateError(null); }}
          onSave={async (values: StrategyFieldValues, quickLinks, tags) => {
            setCreateError(null);
            try {
              const created = await projectStrategyApi.create(projectId, values);
              announceCreated("Strategy", created);
              setCreating(false);
              await commitQuickLinks(created.id, quickLinks);
              await commitTags(created.id, tags);
              await reloadStrategies();
            } catch (err) {
              setCreateError(toErrorMessage(err, "Could not create Strategy."));
            }
          }}
        />
      )}
    </div>
  );
}
