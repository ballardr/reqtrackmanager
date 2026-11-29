/**
 * Module: modules/traceability/RecordStatusView
 *
 * The traceability status of every record of one type, reached from the Coverage tab: each record with its status, the
 * highest level it fails and how many rules it does not meet, meets only through carried-over links or is excepted from.
 *
 * Responsibilities:
 * - Narrow to one status, and widen to the records of parent and child projects, labelled with their project.
 * - Say when the figures count only the projects the viewer can open.
 *
 * Design decisions: the status and scope choices live in the address, so the view comes back as it was left.
 *
 * Dependencies: `statusApi`, `DirectoryTable`, `useProjectScope`.
 */
import { useState } from "react";
import { Link } from "react-router-dom";

import { rowProjectId } from "../../api/projectScope";
import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { FilterPanel } from "../../components/FilterPanel";
import { FilterSelect } from "../../components/FilterSelect";
import { ProjectScopeFilter } from "../../components/ProjectScopeFilter";
import { ProjectScopeLabel } from "../../components/ProjectScopeLabel";
import { cycleSort } from "../../components/sortState";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { useProjectScope } from "../../hooks/useProjectScope";
import { useUrlChoice, useUrlSort } from "../../hooks/useUrlFilter";
import { labelOptions } from "../../utils/labelOptions";
import { sortRows, type SortValue } from "../../utils/sortRows";
import { getArtefactPath } from "../artefactPaths";
import { CountingNotice } from "./CountingNotice";
import {
  RECORD_STATUS_HELP,
  RECORD_STATUS_LABEL,
  RECORD_STATUS_TONE,
  RULE_LEVEL_LABEL,
  RULE_LEVEL_TONE,
  type RecordStatusSummary,
  type RecordStatusValue,
  type TypeStatus,
} from "./ruleTypes";
import { statusApi } from "./traceabilityApi";

const SORT_KEYS = ["record_code", "record_title", "record_state", "record_level", "record_unmet", "record_inherited", "record_excepted"] as const;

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

  useLoadOnChange(async () => {
    try {
      setFound(await statusApi.type(projectId, artefactType, { scope: scope.scope }));
      setFailure(null);
    } catch (err) {
      setFailure(toErrorMessage(err, "The record statuses could not be loaded."));
    }
  }, [projectId, artefactType, scope.scope]);

  const values: Record<string, (row: RecordStatusSummary) => SortValue> = {
    record_code: (row) => row.code || null,
    record_title: (row) => row.title,
    record_state: (row) => RECORD_STATUS_LABEL[row.status],
    record_level: (row) => (row.highest_level ? RULE_LEVEL_LABEL[row.highest_level] : null),
    record_unmet: (row) => row.unmet,
    record_inherited: (row) => row.inherited,
    record_excepted: (row) => row.excepted,
  };
  const columns: DirectoryColumn<RecordStatusSummary>[] = [
    { key: "record_code", label: "Code", sortable: true, render: (row) => row.code || "—" },
    {
      key: "record_title", label: "Record", sortable: true, minWidth: "12rem",
      render: (row) => {
        const path = getArtefactPath(artefactType, rowProjectId(row, projectId), row.record_id);
        const text = <CellText lines={2}>{row.title}</CellText>;
        return <>{path ? <Link to={path}>{text}</Link> : text}<ProjectScopeLabel row={row} /></>;
      },
    },
    {
      key: "record_state", label: "Status", sortable: true,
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
  const shown = useOptionalColumns("traceability_record_status", columns);

  const rows = (found?.records ?? []).filter((row) => !statusFilter || row.status === statusFilter);

  return (
    <section className="card stack" aria-label={`${label} status`}>
      <h2 style={{ margin: 0 }}>{`${label} status`}</h2>
      <FilterPanel sectionKey="traceability.recordStatus" layout="top">
        <FilterSelect
          label="Traceability status" help={RECORD_STATUS_HELP} value={statusFilter} onChange={setStatusFilter}
          allLabel="All statuses" options={labelOptions(RECORD_STATUS_LABEL)}
        />
        <ProjectScopeFilter scope={scope} />
        {shown.chooser}
      </FilterPanel>
      {failure && <p role="alert">{failure}</p>}
      {!found && !failure && <Spinner />}
      {found && (
        <>
          <CountingNotice projectId={projectId} counting={found.cross_project_counting} />
          {found.unevaluated_rules.length > 0 && (
            <p role="alert" style={{ margin: 0 }}>{`Not evaluated: ${found.unevaluated_rules.join(", ")}.`}</p>
          )}
          <DirectoryTable
            ariaLabel="Record status" columns={shown.columns} rows={sortRows(rows, sort, values)} rowKey={(row) => row.record_id}
            sort={sort} onSort={(key) => setSort(cycleSort(sort, key as (typeof SORT_KEYS)[number]))}
            emptyState={<p className="text-muted">{found.records.length > 0 ? "No record has this status." : "No records of this type."}</p>}
          />
        </>
      )}
    </section>
  );
}
