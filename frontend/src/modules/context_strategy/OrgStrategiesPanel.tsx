const NONE: Strategy[] = [];

/**
 * Module: modules/context_strategy/OrgStrategiesPanel
 *
 * The organisation-scoped equivalent of `ProjectStrategiesPage.tsx`: an organisation's own Strategy records, rendered
 * as an `OrgResourcesPage.tsx` `ResourceMenu` group (`module.ts`'s `orgResourceSections`).
 *
 * Placement: an organisation Strategy is content its owners work with and projects reuse, so it sits in Org
 * Resources, not Organisation Settings (configuration) or the Organisation Overview (computed figures). Guiding
 * Principle follows the same placement.
 */
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { ListActions } from "../../components/ListActions";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { FilterCheckbox, FilterPanel } from "../../components/FilterPanel";
import { FilterSelect } from "../../components/FilterSelect";
import { ScopedRecordCode } from "../../components/ScopedRecordCode";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { STRATEGY_SORT_KEYS, STRATEGY_SORT_VALUES } from "./contextStrategySort";
import { orgStrategyApi } from "./api";
import { StrategyFormModal } from "./StrategyFormModal";
import { STRATEGY_PRIORITY_LABEL, STRATEGY_STATUS_LABEL, STRATEGY_STATUS_TONE } from "./types";
import { strategyTypeKey, useStrategyTypeChoices } from "./strategyTypes";
import type { Strategy, StrategyFieldValues, StrategyPriority, StrategyStatus } from "./types";
import { Badge } from "../../components/Badge";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useMayCreateRecord } from "../../hooks/useMayCreateRecord";
import { useListSort } from "../../hooks/useListSort";
import { SortField } from "../../components/SortField";
import { sortRows } from "../../utils/sortRows";
import { filterStringWithSort } from "../../utils/listFilterParams";
import { useStrings } from "../../context/TerminologyContext";
import { labelOptions } from "../../utils/labelOptions";
import { showsEnded } from "../../utils/endedFilter";

export function OrgStrategiesPanel({ orgId }: { orgId: string }) {
  const strings = useStrings();
  const navigate = useNavigate();
  const { showToast } = useToast();
  const [strategies, setStrategies] = useState<Strategy[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<StrategyStatus | "">("");
  const [priorityFilter, setPriorityFilter] = useState<StrategyPriority | "">("");
  const [typeFilter, setTypeFilter] = useState("");
  const typeChoices = useStrategyTypeChoices({ organizationId: orgId });
  const [includeArchived, setIncludeArchived] = useState(false);
  const listEnded = showsEnded(includeArchived, statusFilter);

  const [creating, setCreating] = useState(false);
  const mayCreate = useMayCreateRecord({ organizationId: orgId }, "strategy");
  const [createError, setCreateError] = useState<string | null>(null);

  async function reloadStrategies() {
    try {
      setStrategies(await orgStrategyApi.list(orgId, { include_archived: listEnded }));
      setLoadError(null);
    } catch (err) {
      setLoadError(toErrorMessage(err, "The Context & Strategy module is not enabled for this organisation, or you do not have access to it."));
    }
  }

  useLoadOnChange(reloadStrategies, [orgId, listEnded]);

  const listSort = useListSort("org_strategies", STRATEGY_SORT_KEYS, "code", true);
  const sortedRows = sortRows(strategies ?? NONE, listSort.sort, STRATEGY_SORT_VALUES);

  const columns: DirectoryColumn<Strategy>[] = [
    { key: "title", label: "Title", sortable: true, render: (s) => s.title },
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

  const shown = useOptionalColumns("org_strategies", columns, { empty: strategies?.length === 0 && !includeArchived });

  if (loadError) return <p className="text-muted">{loadError}</p>;
  if (strategies === null) return <Spinner />;

  const typeNames = [...new Set([...typeChoices.names, ...strategies.map((s) => s.strategy_type_name ?? "")])].filter((n) => n !== "");
  const filtered = sortedRows.filter((s) => {
    if (typeFilter && strategyTypeKey(s.strategy_type_name ?? "") !== typeFilter) return false;
    if (statusFilter && s.status !== statusFilter) return false;
    if (priorityFilter && s.priority !== priorityFilter) return false;
    if (search && !`${s.unique_code} ${s.title}`.toLowerCase().includes(search.toLowerCase())) return false;
    return true;
  });

  return (
    <div className="stack">
      <div className="row" style={{ gap: "var(--space-3)", alignSelf: "flex-start" }}>
        {mayCreate && (
          <button className="btn btn-primary" onClick={() => setCreating(true)}>
            New Strategy
          </button>
        )}
        <ListActions
          organizationId={orgId} recordType="strategy" filters={filterStringWithSort({ status: statusFilter, priority: priorityFilter, type: typeFilter, search, include_archived: includeArchived }, listSort.sort)} onImported={reloadStrategies}
        />
        {shown.chooser}
      </div>
      <div className="side-grid">
        <DirectoryTable
          ariaLabel="Organisation strategies"
          columns={shown.columns}
          rows={filtered}
          sort={listSort.sort}
          onSort={listSort.onHeaderSort}
          rowKey={(s) => s.id}
          onRowClick={(s) => navigate(`/orgs/${orgId}/modules/context_strategy/strategies/${s.id}`)}
          emptyState={<p className="text-muted">No organisation-scoped Strategy recorded yet.</p>}
        />
        <FilterPanel
          sectionKey="context_strategy.orgStrategies.list" total={filtered.length}
          search={search} onSearchChange={setSearch} searchPlaceholder="Search Strategy…" searchAriaLabel="Search organisation Strategy"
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
          <SortField list={listSort} columns={columns} titleKey="title" />
          <FilterCheckbox label="Show ended" checked={includeArchived} onChange={setIncludeArchived} />
        </FilterPanel>
      </div>

      {creating && (
        <StrategyFormModal
          scopeLabel="organisation"
          types={typeChoices.choices}
          error={createError}
          onCancel={() => { setCreating(false); setCreateError(null); }}
          onSave={async (values: StrategyFieldValues) => {
            setCreateError(null);
            try {
              await orgStrategyApi.create(orgId, values);
              showToast("Strategy created.");
              setCreating(false);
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
