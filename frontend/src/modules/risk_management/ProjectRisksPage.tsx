/**
 * Module: modules/risk_management/ProjectRisksPage
 *
 * The project's risk register, mounted at `/projects/:projectId/modules/risk_management/risks` (`module.ts`, the
 * "Risks" nav-rail entry).
 *
 * Two views over the same filtered set, switched with `Tabs`:
 * - *Register*: a `DirectoryTable` (code opens the detail page) with inherent and residual rating, status, owner and
 *   next-review columns (each but code, title and status can be hidden with the column chooser, which also offers one combined
 *   Rating column and Components, both off by default), plus a `FilterPanel` (search, status, type, "review overdue", "no effective treatment yet",
 *   archived).
 * - *Matrix*: the configured Likelihood x Consequence grid with the risks plotted by inherent or residual rating
 *   (`RiskMatrix`). Clicking a cell narrows the register to that cell and returns to it.
 *
 * The register opens on open risks only (the "Open only" filter is ticked and visible); a link with a valid `status`,
 * or `open=0`, starts with it off (`hooks/useOpenOnly.ts`). The view, matrix cell and filters are kept in the URL
 * (`hooks/useUrlFilter.ts`), so the register returns as left.
 *
 * Status and type render through their label maps; the backend derives the rating. The project, organisation users,
 * types, scheme and risks are fetched here (no `ProjectContext` provider, as `ProjectDecisionsPage`).
 */
import { ArrowRight } from "lucide-react";

import { RecordCode } from "../../components/RecordCode";
import { useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";

import { api } from "../../api/client";
import type { OrgUser, Project } from "../../api/types";
import type { DirectoryColumn } from "../../components/DirectoryTable";
import { RecordList } from "../../components/RecordList";
import { useViewMode } from "../../components/ViewToggle";
import { FilterBadge } from "../../components/FilterBadge";
import { FilterCheckbox, FilterPanel } from "../../components/FilterPanel";
import { FilterSelect } from "../../components/FilterSelect";
import { ListPageLayout } from "../../components/ListPageLayout";
import { LabeledSelect } from "../../components/LabeledSelect";
import { PrincipalBadge } from "../../components/PrincipalBadge";
import { Spinner } from "../../components/Spinner";
import { Tabs, tabPanelProps } from "../../components/Tabs";
import { useAuth } from "../../context/AuthContext";
import { toErrorMessage } from "../../context/ToastContext";
import { riskApi } from "./api";
import { countPlottable, type RiskMatrixBasis } from "./riskFields";
import { RiskFormModal } from "./RiskFormModal";
import { RiskMatrix } from "./RiskMatrix";
import { RiskRatingBadge } from "./RiskRatingBadge";
import { CONSEQUENCE_AXIS, LIKELIHOOD_AXIS, levelName, useRiskScheme } from "./useRiskScheme";
import { RISK_OPEN_STATUSES, RISK_STATUS_LABEL, RISK_STATUS_TONE } from "./types";
import type { Risk, RiskFieldValues, RiskStatus } from "./types";
import { Badge } from "../../components/Badge";
import { useInitialSearchParams } from "../../hooks/useInitialSearchParams";
import { useOpenOnly } from "../../hooks/useOpenOnly";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { usePageListEmpty } from "../../hooks/usePageListEmpty";
import { useUrlChoice, useUrlFlag, useUrlText } from "../../hooks/useUrlFilter";
import { addSortParams, TIME_SORT_KEYS, useListSort } from "../../hooks/useListSort";
import { SortField } from "../../components/SortField";
import { sortRows, TIME_SORT_VALUES, type SortValue } from "../../utils/sortRows";
import { useCommitQuickLinks } from "../../hooks/useCommitQuickLinks";
import { useCommitTags } from "../../hooks/useCommitTags";
import { useCreatedToast } from "../../hooks/useCreatedToast";
import { rowProjectId } from "../../api/projectScope";
import { ProjectScopeFilter } from "../../components/ProjectScopeFilter";
import { ProjectScopeLabel } from "../../components/ProjectScopeLabel";
import { useProjectScope } from "../../hooks/useProjectScope";
import { useTagFilter } from "../../hooks/useTagFilter";
import { addSharedListFilters } from "../../utils/listFilterParams";
import { TagFilterField } from "../../components/TagFilterField";
import { useStrings } from "../../context/TerminologyContext";
import { RISK_HELP } from "./help";
import { labelOptions } from "../../utils/labelOptions";
import { LEGACY_STATUS_PARAMS } from "../../utils/legacyStatus";
import { showsEnded } from "../../utils/endedFilter";

type View = "register" | "matrix";

const BASIS_OPTIONS = [
  { value: "inherent", label: "Inherent rating" },
  { value: "residual", label: "Residual rating" },
];

/** A matrix cell the register is narrowed to (the levels of the risk's inherent or residual rating). */
interface CellFilter {
  basis: RiskMatrixBasis;
  likelihoodLevelId: string;
  consequenceLevelId: string;
}

const VIEW_PARAMS: readonly View[] = ["matrix"];
const BASIS_PARAMS: readonly RiskMatrixBasis[] = ["residual"];

/** The matrix cell as one URL value, `basis~likelihoodLevelId~consequenceLevelId`. */
function formatCell(cell: CellFilter): string {
  return [cell.basis, cell.likelihoodLevelId, cell.consequenceLevelId].join("~");
}

/** Reads `formatCell`'s value back; anything malformed is no cell filter. */
function parseCell(value: string): CellFilter | null {
  const [basis, likelihoodLevelId, consequenceLevelId, ...rest] = value.split("~");
  if ((basis !== "inherent" && basis !== "residual") || !likelihoodLevelId || !consequenceLevelId || rest.length > 0) return null;
  return { basis, likelihoodLevelId, consequenceLevelId };
}

function inCell(risk: Risk, cell: CellFilter): boolean {
  const likelihood = cell.basis === "inherent" ? risk.inherent_likelihood_level_id : risk.residual_likelihood_level_id;
  const consequence = cell.basis === "inherent" ? risk.inherent_consequence_level_id : risk.residual_consequence_level_id;
  return likelihood === cell.likelihoodLevelId && consequence === cell.consequenceLevelId;
}

const RISK_SORT_KEYS = ["code", "title", "type", "inherent", "residual", "rating", "status", "owner", "review", ...TIME_SORT_KEYS] as const;

/** Sortable value of each sortable column; a rating sorts by its normalised score, so the order follows severity. */
const RISK_SORT_VALUES: Record<string, (risk: Risk) => SortValue> = {
  ...TIME_SORT_VALUES,
  code: (r) => r.unique_code,
  title: (r) => r.title,
  type: (r) => r.risk_type_name,
  inherent: (r) => r.inherent_rating?.normalised ?? null,
  residual: (r) => r.residual_rating?.normalised ?? null,
  rating: (r) => r.residual_rating?.normalised ?? r.inherent_rating?.normalised ?? null,
  status: (r) => RISK_STATUS_LABEL[r.status],
  owner: (r) => r.owner?.label ?? null,
  review: (r) => r.review_date,
};

export function ProjectRisksPage() {
  const strings = useStrings();
  const { projectId } = useParams<{ projectId: string }>();
  const { user } = useAuth();
  const commitQuickLinks = useCommitQuickLinks(projectId ?? "", "risk");
  const commitTags = useCommitTags(projectId ?? "", "risk");
  const announceCreated = useCreatedToast(projectId ?? "", "risk");
  const initial = useInitialSearchParams();
  const scheme = useRiskScheme(projectId);
  const [project, setProject] = useState<Project | null>(null);
  const [orgUsers, setOrgUsers] = useState<OrgUser[]>([]);
  const [riskTypes, setRiskTypes] = useState<{ id: string; name: string }[]>([]);
  const [risks, setRisks] = useState<Risk[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  // The view, matrix basis, matrix cell and filters live in the URL so the register comes back as it was
  // left after a visit to a record.
  const [viewParam, setViewParam] = useUrlChoice("view", VIEW_PARAMS);
  const view: View = viewParam || "register";
  const setView = (next: View) => setViewParam(next === "matrix" ? "matrix" : "");
  const [basisParam, setBasisParam] = useUrlChoice("basis", BASIS_PARAMS);
  const basis: RiskMatrixBasis = basisParam || "inherent";
  const setBasis = (next: RiskMatrixBasis) => setBasisParam(next === "residual" ? "residual" : "");
  const [cellParam, setCellParam] = useUrlText("cell");
  const cell = useMemo(() => parseCell(cellParam), [cellParam]);
  const setCell = (next: CellFilter | null) => setCellParam(next ? formatCell(next) : "");
  const [search, setSearch] = useUrlText("q");
  const [statusFilter, setStatusFilter] = useUrlChoice("status", Object.keys(RISK_STATUS_LABEL) as RiskStatus[], LEGACY_STATUS_PARAMS);
  const [openOnly, setOpenOnly] = useOpenOnly(initial, Object.keys(RISK_STATUS_LABEL));
  const [typeFilter, setTypeFilter] = useUrlText("type");
  const [overdueOnly, setOverdueOnly] = useUrlFlag("overdue");
  const [untreatedOnly, setUntreatedOnly] = useUrlFlag("untreated");
  const [includeArchived, setIncludeArchived] = useUrlFlag("archived");
  const listEnded = showsEnded(includeArchived, statusFilter);
  const listSort = useListSort("risks", RISK_SORT_KEYS, "code");
  const viewMode = useViewMode("risk_management.risks", "list");
  const tagFilter = useTagFilter();
  const projectScope = useProjectScope(projectId);

  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    if (!projectId) return;
    api.get<Project>(`/api/v1/projects/${projectId}`).then((proj) => {
      setProject(proj);
      api.get<OrgUser[]>(`/api/v1/orgs/${proj.organization_id}/users`).then(setOrgUsers).catch(() => setOrgUsers([]));
    });
    riskApi
      .listTypes(projectId)
      .then((types) => setRiskTypes(types.filter((t) => t.is_enabled).map((t) => ({ id: t.id, name: t.name }))))
      .catch(() => setRiskTypes([]));
  }, [projectId]);

  useEffect(() => {
    if (!projectId) return;
    let active = true;
    riskApi
      .list(projectId, { include_archived: listEnded, ...tagFilter.listFilters, project_scope: projectScope.scope })
      .then((list) => {
        if (!active) return;
        setRisks(list);
        setLoadError(null);
      })
      .catch((err) => {
        if (active) setLoadError(toErrorMessage(err, "Risk Management is not enabled for this project, or you do not have access to it."));
      });
    return () => {
      active = false;
    };
  }, [projectId, listEnded, refreshKey, tagFilter.listFilters, projectScope.scope]);

  /** The register's filters by the names its export takes; the server applies the same rules the page does. */
  function filterParams(): URLSearchParams {
    const params = new URLSearchParams();
    if (statusFilter) params.set("status", statusFilter);
    if (typeFilter) params.set("type", typeFilter);
    if (search.trim()) params.set("search", search.trim());
    if (includeArchived) params.set("include_archived", "true");
    if (openOnly) params.set("open_only", "true");
    if (overdueOnly) params.set("review_overdue", "true");
    if (untreatedOnly) params.set("untreated", "true");
    if (cell) params.set("cell", formatCell(cell));
    addSharedListFilters(params, tagFilter, projectScope);
    addSortParams(params, listSort.sort);
    return params;
  }

  const matches = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return (r: Risk, applyOpenOnly: boolean) => {
      if (applyOpenOnly && !RISK_OPEN_STATUSES.includes(r.status)) return false;
      if (statusFilter && r.status !== statusFilter) return false;
      if (typeFilter && r.risk_type_id !== typeFilter) return false;
      if (overdueOnly && !r.is_review_overdue) return false;
      if (untreatedOnly && r.is_effectively_treated) return false;
      if (cell && !inCell(r, cell)) return false;
      if (needle && !`${r.unique_code} ${r.title} ${r.statement}`.toLowerCase().includes(needle)) return false;
      return true;
    };
  }, [search, statusFilter, typeFilter, overdueOnly, untreatedOnly, cell]);
  const filtered = useMemo(() => (risks ?? []).filter((r) => matches(r, openOnly)), [risks, matches, openOnly]);

  const columns: DirectoryColumn<Risk>[] = [
    { key: "code", label: "Code", sortable: true, render: (r) => <RecordCode code={r.unique_code} ownerProjectCode={r.from_project_code} /> },
    { key: "title", label: "Title", sortable: true, render: (r) => <>{r.title}<ProjectScopeLabel row={r} /></> },
    { key: "type", label: "Type", sortable: true, optional: true, render: (r) => r.risk_type_name ?? "—" },
    { key: "inherent", label: "Inherent", sortable: true, optional: true, render: (r) => <RiskRatingBadge rating={r.inherent_rating} /> },
    { key: "residual", label: "Residual", sortable: true, optional: true, render: (r) => <RiskRatingBadge rating={r.residual_rating} /> },
    {
      key: "rating", label: "Rating", sortable: true, optional: true, defaultHidden: true, help: RISK_HELP.riskRating,
      render: (r) => (
        <span style={{ display: "inline-flex", alignItems: "center", gap: "var(--space-1)" }}>
          <RiskRatingBadge rating={r.inherent_rating} />
          <ArrowRight size={14} role="img" aria-label="after treatment" />
          <RiskRatingBadge rating={r.residual_rating} />
        </span>
      ),
    },
    {
      key: "status", label: "Status", sortable: true,
      render: (r) => (
        <FilterBadge
          tone={RISK_STATUS_TONE[r.status]} active={statusFilter === r.status}
          onClick={() => setStatusFilter(statusFilter === r.status ? "" : r.status)}
        >
          {RISK_STATUS_LABEL[r.status]}
        </FilterBadge>
      ),
    },
    { key: "owner", label: "Owner", sortable: true, optional: true, render: (r) => <PrincipalBadge principal={r.owner} placeholder="—" /> },
    {
      key: "review", label: "Next review", sortable: true, optional: true,
      render: (r) => r.review_date
        ? <span><span className="directory-table-date">{r.review_date}</span>{r.is_review_overdue && <> <Badge tone="danger">Overdue</Badge></>}</span>
        : "—",
    },
  ];

  const shown = useOptionalColumns("risks", columns, { empty: usePageListEmpty(risks), records: { projectId, artefactType: "risk", rows: risks, rowId: (r) => r.id, componentsOptional: true } });

  if (!projectId) return null;
  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (risks === null || project === null) return <Spinner />;

  // An empty register the "Open only" default caused says so, so it is not read as "nothing recorded".
  const emptyBecauseOfOpenOnly = openOnly && filtered.length === 0 && risks.some((r) => matches(r, false));
  const unplotted = filtered.length - countPlottable(filtered, basis);

  return (
    <div className="stack">
      <ListPageLayout
        title="Risks"
        columnChooser={view === "register" ? shown.chooser : null}
        records={{ projectId, recordType: "risk", filters: filterParams().toString(), onImported: () => setRefreshKey((k) => k + 1) }}
        actions={
          <button className="btn btn-primary" style={{ alignSelf: "flex-start" }} onClick={() => setCreating(true)}>
            New risk
          </button>
        }
        filter={
          <FilterPanel
            sectionKey="risks.list" total={filtered.length}
            search={search} onSearchChange={setSearch} searchPlaceholder="Search risks…" searchAriaLabel="Search risks"
          >
            <FilterSelect
              label={strings.filters.status}
              value={statusFilter}
              onChange={setStatusFilter}
              allLabel="All statuses"
              options={labelOptions(RISK_STATUS_LABEL)}
            />
            <FilterSelect
              label="Risk type"
              value={typeFilter}
              onChange={setTypeFilter}
              allLabel="All types"
              options={riskTypes.map((t) => ({ value: t.id, label: t.name }))}
            />
            <FilterCheckbox label="Open only" checked={openOnly} onChange={setOpenOnly} />
            <FilterCheckbox label="Review overdue" checked={overdueOnly} onChange={setOverdueOnly} />
            <FilterCheckbox label="No effective treatment" checked={untreatedOnly} onChange={setUntreatedOnly} />
            <ProjectScopeFilter scope={projectScope} />
            {projectId && <TagFilterField projectId={projectId} artefactType="risk" filter={tagFilter} />}
            <SortField list={listSort} columns={columns} />
            <FilterCheckbox label="Show ended" checked={includeArchived} onChange={setIncludeArchived} />
          </FilterPanel>
        }
      >
        <Tabs
          idPrefix="risks-view"
          tabs={[{ key: "register", label: "Register" }, { key: "matrix", label: "Matrix" }]}
          active={view}
          onChange={setView}
        />
          <div className="stack" {...tabPanelProps("risks-view", view)}>
            {cell && (
              <div className="row" style={{ gap: "var(--space-3)", alignItems: "center" }}>
                <Badge>
                  {cell.basis === "inherent" ? "Inherent" : "Residual"}:{" "}
                  {levelName(scheme, LIKELIHOOD_AXIS, cell.likelihoodLevelId)} likelihood,{" "}
                  {levelName(scheme, CONSEQUENCE_AXIS, cell.consequenceLevelId)} consequence
                </Badge>
                <button className="btn" onClick={() => setCell(null)}>Clear matrix filter</button>
              </div>
            )}
            {view === "register" ? (
              <RecordList
                view={viewMode} tile={{ name: (r) => r.title, extra: (r) => <ProjectScopeLabel row={r} /> }}
                ariaLabel="Risks"
                columns={shown.columns}
                rows={sortRows(filtered, listSort.sort, RISK_SORT_VALUES)}
                sort={listSort.sort}
                onSort={listSort.onHeaderSort}
                rowKey={(r) => r.id}
                placements={{ projectId, artefactType: "risk", rowId: (r) => r.id, showComponents: shown.componentsShown }}
                rowHref={(r) => `/projects/${rowProjectId(r, projectId)}/modules/risk_management/risks/${r.id}`}
                emptyState={
                  <p className="text-muted">
                    {emptyBecauseOfOpenOnly
                      ? "No open Risks. Untick Open only to include transferred, avoided, realised, rejected, completed, withdrawn and abandoned ones."
                      : risks.length === 0 ? "No Risks recorded for this project yet." : "No Risks match these filters."}
                  </p>
                }
              />
            ) : (
              <div className="stack">
                <LabeledSelect helpNotNeeded
                  label="Plot by" value={basis} onChange={(next) => setBasis(next as RiskMatrixBasis)}
                  options={BASIS_OPTIONS} placeholder={null}
                />
                <RiskMatrix
                  scheme={scheme} risks={filtered} basis={basis}
                  onCellClick={(likelihoodLevelId, consequenceLevelId) => {
                    setCell({ basis, likelihoodLevelId, consequenceLevelId });
                    setView("register");
                  }}
                />
                {unplotted > 0 && (
                  <p className="text-muted" style={{ margin: 0 }}>
                    {unplotted} risk{unplotted === 1 ? " has" : "s have"} no {basis} likelihood and consequence, so {unplotted === 1 ? "is not" : "are not"} plotted.
                  </p>
                )}
              </div>
            )}
          </div>
      </ListPageLayout>

      {creating && (
        <RiskFormModal
          scheme={scheme}
          riskTypes={riskTypes}
          orgUsers={orgUsers}
          organizationId={project.organization_id}
          projectId={projectId}
          currentUserId={user?.id}
          error={createError}
          onCancel={() => { setCreating(false); setCreateError(null); }}
          onSave={async (values: RiskFieldValues, _changeNote, quickLinks, tags) => {
            setCreateError(null);
            try {
              const created = await riskApi.create(projectId, values);
              announceCreated("Risk", created);
              setCreating(false);
              await commitQuickLinks(created.id, quickLinks);
              await commitTags(created.id, tags);
              setRefreshKey((k) => k + 1);
            } catch (err) {
              setCreateError(toErrorMessage(err, "Could not create risk."));
            }
          }}
        />
      )}
    </div>
  );
}
