/**
 * Module: modules/traceability/RecordStatusView
 *
 * The traceability status of every record of one type, reached from the Coverage tab: each record with its status, the
 * highest level it fails and how many rules it does not meet, meets only through carried-over links or is excepted from.
 *
 * Responsibilities:
 * - Narrow to one status, and widen to the records of parent and child projects, labelled with their project.
 * - Say when a link was left out because the viewer may not open the record it leads to.
 *
 * Design decisions:
 * - The status, scope and sort choices live in the address, so the view comes back as it was left.
 * - A type can hold tens of thousands of records across child projects, so the table loads a page at a time and the
 *   server filters and orders: ordered by code or title it judges only the page's records. A status filter or any other
 *   order judges every record, and takes accordingly.
 *
 * Dependencies: `statusApi`, `DirectoryTable`, `useProjectScope`.
 */
import { useRef, useState } from "react";
import { Link } from "react-router-dom";

import { rowProjectId } from "../../api/projectScope";
import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { FilteredList, type ActiveFilter } from "../../components/FilteredList";
import { FilterSelect } from "../../components/FilterSelect";
import { ProjectScopeFilter } from "../../components/ProjectScopeFilter";
import { ProjectScopeLabel } from "../../components/ProjectScopeLabel";
import { RecordCode } from "../../components/RecordCode";
import { cycleSort } from "../../components/sortState";
import { LoadMoreButton } from "../../components/LoadMoreButton";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage } from "../../context/ToastContext";
import { useListPosition, useRestoredRowCount } from "../../hooks/useListPosition";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { useProjectScope } from "../../hooks/useProjectScope";
import { useRecordFilterChips } from "../../hooks/useRecordFilterChips";
import { useUrlChoice, useUrlSort } from "../../hooks/useUrlFilter";
import { labelOptions } from "../../utils/labelOptions";
import { getArtefactPath } from "../artefactPaths";
import { withCountingHelp } from "./countingHelp";
import { CountingNotice } from "./CountingNotice";
import {
  RECORD_STATUS_HELP,
  RECORD_STATUS_LABEL,
  RECORD_STATUS_TONE,
  RULE_LEVEL_LABEL,
  RULE_LEVEL_TONE,
  type RecordStatusSummary,
  type RecordStatusValue,
  type StatusSort,
  type TypeStatus,
} from "./ruleTypes";
import { statusApi } from "./traceabilityApi";

const SORT_KEYS = ["record_code", "record_title", "record_state", "record_level", "record_unmet", "record_inherited", "record_excepted"] as const;

/** The server's order for each sortable column; a long list is ordered where it is held. */
const SERVER_SORT: Record<(typeof SORT_KEYS)[number], StatusSort> = {
  record_code: "code", record_title: "title", record_state: "status", record_level: "level", record_unmet: "unmet",
  record_inherited: "inherited", record_excepted: "excepted",
};
const PAGE_SIZE = 100;

/**
 * @param projectId The project.
 * @param artefactType The record type.
 * @param label The type's name.
 */
export function RecordStatusView({ projectId, artefactType, label }: { projectId: string; artefactType: string; label: string }) {
  const scope = useProjectScope(projectId);
  const [statusFilter, setStatusFilter] = useUrlChoice("record_status", Object.keys(RECORD_STATUS_LABEL) as RecordStatusValue[]);
  const [sort, setSort] = useUrlSort(SORT_KEYS);
  const [found, setFound] = useState<TypeStatus | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [reading, setReading] = useState(true);
  const latestRequest = useRef(0);
  const limitFor = useRestoredRowCount(PAGE_SIZE);
  useListPosition({ ready: !reading && found !== null, loaded: found?.records.length ?? 0 });

  async function read(offset: number) {
    // A large type takes seconds, so an answer to an earlier choice can arrive after a later one: only the latest counts.
    const request = (latestRequest.current += 1);
    setReading(true);
    try {
      const page = await statusApi.page(projectId, artefactType, scope.scope, {
        status: statusFilter || null, sort: sort ? SERVER_SORT[sort.key] : "code", order: sort?.direction ?? "asc",
        limit: limitFor(offset), offset,
      });
      if (request !== latestRequest.current) return;
      setFound((current) => (offset > 0 && current
        ? { ...page, records: [...current.records, ...page.records], links_left_out: current.links_left_out || page.links_left_out }
        : page));
      setFailure(null);
    } catch (err) {
      if (request !== latestRequest.current) return;
      setFailure(toErrorMessage(err, "The record statuses could not be loaded."));
    }
    setReading(false);
  }
  useLoadOnChange(() => read(0), [projectId, artefactType, scope.scope, statusFilter, sort?.key, sort?.direction]);

  const columns: DirectoryColumn<RecordStatusSummary>[] = [
    { key: "record_code", label: "Code", sortable: true, render: (row) => (row.code ? <RecordCode code={row.code} ownerProjectCode={row.from_project_code} /> : "—") },
    {
      key: "record_title", label: "Record", sortable: true, minWidth: "12rem",
      render: (row) => {
        const path = getArtefactPath(artefactType, rowProjectId(row, projectId), row.record_id);
        const text = <CellText lines={2}>{row.title}</CellText>;
        return <>{path ? <Link to={path}>{text}</Link> : text}<ProjectScopeLabel row={row} /></>;
      },
    },
    {
      key: "record_state", label: "Status", sortable: true, help: withCountingHelp(RECORD_STATUS_HELP, found?.cross_project_counting),
      render: (row) => <Badge tone={RECORD_STATUS_TONE[row.status]}>{RECORD_STATUS_LABEL[row.status]}</Badge>,
    },
    {
      key: "record_level", label: "Highest level failed", sortable: true, optional: true,
      render: (row) => (row.highest_level ? <Badge tone={RULE_LEVEL_TONE[row.highest_level]}>{RULE_LEVEL_LABEL[row.highest_level]}</Badge> : "—"),
    },
    { key: "record_unmet", label: "Rules not met", sortable: true, optional: true, render: (row) => row.unmet },
    { key: "record_inherited", label: "Rules inherited", sortable: true, optional: true, defaultHidden: true, render: (row) => row.inherited },
    { key: "record_excepted", label: "Rules excepted", sortable: true, optional: true, render: (row) => row.excepted },
  ];
  const shown = useOptionalColumns("traceability_record_status", columns, {
    empty: found?.total === 0 && !statusFilter && scope.scope === "this",
  });

  const scopeChips = useRecordFilterChips(undefined, scope);
  const filterChips: ActiveFilter[] = [
    ...(statusFilter ? [{ key: "status", label: `Traceability status: ${RECORD_STATUS_LABEL[statusFilter]}`, onRemove: () => setStatusFilter("") }] : []),
    ...scopeChips,
  ];
  function clearFilters() {
    setStatusFilter("");
    scope.setScope("this");
  }

  return (
    <section className="card stack" aria-label={`${label} status`}>
      <h2 style={{ margin: 0 }}>{`${label} status`}</h2>
      <FilteredList
        sectionKey="traceability.recordStatus" activeFilters={filterChips} onClearFilters={clearFilters} toolbar={shown.chooser}
        filters={(
          <>
            <FilterSelect
              label="Traceability status" help={RECORD_STATUS_HELP} value={statusFilter} onChange={setStatusFilter}
              allLabel="All statuses" options={labelOptions(RECORD_STATUS_LABEL)}
            />
            <ProjectScopeFilter scope={scope} />
          </>
        )}
      >
      {failure && <p role="alert">{failure}</p>}
      {reading && !failure && <Spinner label="Reading the record statuses…" />}
      {found && (
        <div className="stack" aria-busy={reading} style={reading ? { opacity: 0.55 } : undefined}>
          <CountingNotice leftOut={found.links_left_out} />
          {found.unevaluated_rules.length > 0 && (
            <p role="alert" style={{ margin: 0 }}>{`Not evaluated: ${found.unevaluated_rules.join(", ")}.`}</p>
          )}
          <DirectoryTable
            ariaLabel="Record status" columns={shown.columns} rows={found.records} rowKey={(row) => row.record_id}
            sort={sort} onSort={(key) => setSort(cycleSort(sort, key as (typeof SORT_KEYS)[number]))}
            emptyState={<p className="text-muted">{statusFilter ? "No record has this status." : "No records of this type."}</p>}
          />
          <LoadMoreButton loaded={found.records.length} total={found.total} onClick={() => void read(found.records.length)} />
        </div>
      )}
      </FilteredList>
    </section>
  );
}
