/**
 * Module: modules/compliance/ProjectStandardsList
 *
 * The Standards tab of the project Compliance page (requirements doc §7): every standard assigned to the project, with search,
 * filters (compliance, version, target date, archived), a table or tiles, and the compliance report as its Export (§29). The
 * filters, the search and the sort are in the address and work on the rows the page has loaded.
 *
 * Design decisions:
 * - An assignment is not a registered record type, so the list has no record Import; its Export is the compliance report,
 *   which covers the whole project whatever the filters.
 * - An archived assignment is out of the project's status, so it is left out until **Show archived** is on.
 */
import { useMemo } from "react";

import type { DirectoryColumn } from "../../components/DirectoryTable";
import { FilterCheckbox, FilterPanel } from "../../components/FilterPanel";
import { FilterSelect } from "../../components/FilterSelect";
import { ListPageLayout } from "../../components/ListPageLayout";
import { RecordList } from "../../components/RecordList";
import { ReportExportButton } from "../../components/ReportExportButton";
import { SortField } from "../../components/SortField";
import { useViewMode } from "../../components/ViewToggle";
import { useListSort } from "../../hooks/useListSort";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { useUrlChoice, useUrlFlag, useUrlText } from "../../hooks/useUrlFilter";
import { labelOptions } from "../../utils/labelOptions";
import { sortRows, type SortValue } from "../../utils/sortRows";
import { COMPLIANCE_REPORT_KINDS, type ComplianceReportKind } from "./api";
import { COMPLIANCE_FILTER_LABEL } from "./filterLabels";
import { COMPLIANCE_HELP } from "./help";
import type { ProjectComplianceFrame } from "./projectPageFrame";
import {
  matchesTargetDate, STANDARD_STATE_LABEL, STANDARD_STATES, standardState, TARGET_DATE_FILTERS, TARGET_DATE_LABEL, type AssignmentRow,
} from "./standardFilters";
import { complianceRiskLabel, type ProjectCompliance } from "./types";

const SORT_KEYS = ["standard", "version", "compliance", "outstanding", "target_date"] as const;

const standardName = ({ assignment }: AssignmentRow) => `${assignment.standard_reference} — ${assignment.standard_name}`;

/** Sortable value of each sortable column. */
const SORT_VALUES: Record<string, (row: AssignmentRow) => SortValue> = {
  standard: standardName,
  version: (row) => row.assignment.version_label,
  compliance: (row) => row.status?.compliance_percentage ?? null,
  outstanding: (row) => (row.status ? complianceRiskLabel(row.status) : null),
  target_date: (row) => row.assignment.target_compliance_date,
};

/**
 * @param frame The page's title and tab strip.
 * @param rows The project's assignments with their status.
 * @param onOpen Opens one assignment.
 * @param onAssign Opens the Assign standard dialog.
 * @param onDownload Downloads the project's compliance report.
 */
export function ProjectStandardsList({ frame, rows, onOpen, onAssign, onDownload }: {
  frame: ProjectComplianceFrame;
  rows: AssignmentRow[];
  onOpen: (assignment: ProjectCompliance) => void;
  onAssign: () => void;
  onDownload: (kind: ComplianceReportKind) => Promise<void>;
}) {
  const [search, setSearch] = useUrlText("q");
  const [state, setState] = useUrlChoice("compliance", STANDARD_STATES);
  const [version, setVersion] = useUrlText("version");
  const [target, setTarget] = useUrlChoice("target", TARGET_DATE_FILTERS);
  const [showArchived, setShowArchived] = useUrlFlag("archived");
  const listSort = useListSort("compliance_project_standards", SORT_KEYS, "standard");
  const viewMode = useViewMode("compliance.projectStandards", "list");

  const versions = useMemo(
    () => [...new Set(rows.map((row) => row.assignment.version_label))].sort((a, b) => a.localeCompare(b, undefined, { numeric: true })),
    [rows],
  );
  const filtered = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return rows.filter((row) => (
      (showArchived || !row.assignment.is_archived)
      && (!state || standardState(row) === state)
      && (!version || row.assignment.version_label === version)
      && (!target || matchesTargetDate(row, target))
      && (!needle || `${standardName(row)} ${row.assignment.version_label}`.toLowerCase().includes(needle))
    ));
  }, [rows, search, state, version, target, showArchived]);

  const columns: DirectoryColumn<AssignmentRow>[] = [
    { key: "standard", label: "Standard", sortable: true, minWidth: "16rem", render: standardName },
    { key: "version", label: "Version", sortable: true, optional: true, render: (row) => row.assignment.version_label },
    {
      key: "compliance", label: "Compliance", sortable: true,
      render: (row) => (row.assignment.is_archived
        ? "Archived"
        : row.status ? `${row.status.compliance_percentage.toFixed(1)}% (${row.status.applicable_count} applicable)` : "—"),
    },
    {
      key: "outstanding", label: "Non-compliant", sortable: true, optional: true,
      render: (row) => (row.status ? complianceRiskLabel(row.status) : "—"),
    },
    { key: "target_date", label: "Target date", sortable: true, optional: true, render: (row) => row.assignment.target_compliance_date ?? "—" },
  ];
  const shown = useOptionalColumns("compliance_standards_by_project", columns, { empty: rows.length === 0 });

  const onlyArchived = rows.length > 0 && rows.every((row) => row.assignment.is_archived) && !showArchived;
  return (
    <ListPageLayout
      {...frame}
      columnChooser={shown.chooser}
      actions={
        <>
          <button type="button" className="btn btn-primary" onClick={onAssign}>Assign standard</button>
          <ReportExportButton onDownload={onDownload} kinds={COMPLIANCE_REPORT_KINDS} />
        </>
      }
      filter={
        <FilterPanel
          sectionKey="projectCompliance.standards" total={filtered.length}
          search={search} onSearchChange={setSearch} searchPlaceholder="Search standards…" searchAriaLabel="Search standards"
        >
          <FilterSelect
            label="Compliance" value={state} onChange={setState} allLabel="All states" help={COMPLIANCE_HELP.complianceStandardState}
            options={labelOptions(STANDARD_STATE_LABEL)}
          />
          <FilterSelect
            label={COMPLIANCE_FILTER_LABEL.standardVersion} value={version} onChange={setVersion} allLabel="All versions"
            options={versions.map((label) => ({ value: label, label }))}
          />
          <FilterSelect
            label="Target date" value={target} onChange={setTarget} allLabel="All target dates" help={COMPLIANCE_HELP.targetDateFilter}
            options={labelOptions(TARGET_DATE_LABEL)}
          />
          <SortField list={listSort} columns={columns} titleKey="standard" timeChoices={false} />
          <FilterCheckbox label="Show archived" checked={showArchived} onChange={setShowArchived} />
        </FilterPanel>
      }
    >
      <RecordList
        view={viewMode} tile={{ name: standardName }}
        ariaLabel="Compliance standards assigned to this project"
        columns={shown.columns} rows={sortRows(filtered, listSort.sort, SORT_VALUES)} rowKey={(row) => row.assignment.id}
        sort={listSort.sort} onSort={listSort.onHeaderSort}
        onRowClick={(row) => onOpen(row.assignment)}
        emptyState={
          <p className="text-muted">
            {rows.length === 0
              ? "No compliance standards assigned to this project yet."
              : onlyArchived ? "Every assigned standard is archived. Tick Show archived to include them." : "No assigned standards match these filters."}
          </p>
        }
      />
    </ListPageLayout>
  );
}
