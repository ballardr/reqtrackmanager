/**
 * Module: modules/traceability/CoverageTab
 *
 * The Coverage tab of the Traceability page: how complete the project's links are. With matrices on it shows orphans and
 * rule standing per record type and how far each matrix's first column reaches; with rules on it opens the status of a
 * type's records.
 *
 * Responsibilities:
 * - Link an orphan count to that type's list narrowed to orphans.
 * - Search the record types and narrow them to those with a gap.
 * - Open a type's record status (`?type=`), and bring it into view when the person asks for it here or from the Rules tab.
 * - Count excepted records apart from complete ones.
 *
 * Design decisions:
 * - With matrices off there is no coverage read, so the record types offered are those the rules judge.
 * - Record types and matrices are read separately and each is shown when it arrives, with its own progress indicator and
 *   retry: the two coverage reads are computed from every link of the project and take seconds on a large one.
 *
 * Dependencies: `matrixApi.coverage`, `ruleApi`, `RecordStatusView`.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, NavigationType, useNavigationType } from "react-router-dom";

import { ActionMenu } from "../../components/ActionMenu";
import { DEFAULT_LIST_CAP } from "../../components/CappedList";
import { CellText } from "../../components/CellText";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { FilteredRows } from "../../components/FilteredRows";
import { LoadFailed } from "../../components/LoadFailed";
import { cycleSort } from "../../components/sortState";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { useUrlChoice, useUrlSort, useUrlText } from "../../hooks/useUrlFilter";
import { sortRows, type SortValue } from "../../utils/sortRows";
import { getArtefactListPath } from "../artefactPaths";
import { withCountingHelp } from "./countingHelp";
import { CountingNotice } from "./CountingNotice";
import { RecordStatusView } from "./RecordStatusView";
import { asksNow } from "./ruleFacts";
import {
  type Coverage,
  type EffectiveRule,
  type MatrixCoverage,
  type StatusCounting,
  type TypeCoverage,
} from "./ruleTypes";
import { matrixApi, ruleApi, type CoveragePart } from "./traceabilityApi";

const percent = (value: number | null) => (value === null ? "—" : `${value}%`);

const COMPLETE_HELP =
  "The share of the records a rule applies to that meet every rule. A record with an approved exception, or a rule met only through inherited links, is not included.";
const REACH_HELP = "For each column of the matrix, how many of the first column's records have at least one record there.";

type TypeGap = "orphans" | "unmet" | "no_rules";
const GAP_LABEL: Record<TypeGap, string> = { orphans: "Has orphans", unmet: "Has unmet rules", no_rules: "No rules apply" };
const GAP_HELP: Record<TypeGap, string> = {
  orphans: "Has orphans: at least one record has no link.",
  unmet: "Has unmet rules: at least one record does not meet a rule that applies to it.",
  no_rules: "No rules apply: no rule applies to a record of the type.",
};

/** The gaps a record type has; it can have several. */
const gapsOf = (row: TypeCoverage): TypeGap[] => [
  ...(row.orphans > 0 ? ["orphans" as const] : []),
  ...((row.rules?.incomplete ?? 0) > 0 ? ["unmet" as const] : []),
  ...((row.rules?.applicable ?? 0) === 0 ? ["no_rules" as const] : []),
];

const TYPE_KEYS = ["type_label", "type_total", "type_orphans", "type_linked", "type_complete", "type_excepted", "type_incomplete"] as const;

function TypesTable({
  types, projectId, counting, rulesOn, onShowStatus,
}: {
  types: TypeCoverage[]; projectId: string; counting: StatusCounting | null; rulesOn: boolean; onShowStatus: (artefactType: string) => void;
}) {
  const [sort, setSort] = useUrlSort(TYPE_KEYS);
  const [search, setSearch] = useUrlText("type_search");
  const gaps: TypeGap[] = rulesOn ? ["orphans", "unmet", "no_rules"] : ["orphans"];
  const [gap, setGap] = useUrlChoice("type_gap", gaps);
  const values: Record<string, (row: TypeCoverage) => SortValue> = {
    type_label: (row) => row.label,
    type_total: (row) => row.total,
    type_orphans: (row) => row.orphans,
    type_linked: (row) => row.percent_linked,
    type_complete: (row) => row.rules?.percent_complete ?? null,
    type_excepted: (row) => row.rules?.excepted ?? null,
    type_incomplete: (row) => row.rules?.incomplete ?? null,
  };
  const columns: DirectoryColumn<TypeCoverage>[] = [
    { key: "type_label", label: "Record type", sortable: true, minWidth: "10rem", render: (row) => <CellText lines={2}>{row.label}</CellText> },
    { key: "type_total", label: "Records", sortable: true, render: (row) => row.total },
    {
      key: "type_orphans", label: "Orphans", sortable: true,
      render: (row) => {
        const path = getArtefactListPath(row.artefact_type, projectId);
        if (!path || row.orphans === 0) return row.orphans;
        return <Link to={`${path}${path.includes("?") ? "&" : "?"}record_filter=orphans`} aria-label={`Show ${row.orphans} orphan ${row.label} records`}>{row.orphans}</Link>;
      },
    },
    { key: "type_linked", label: "Linked", sortable: true, optional: true, render: (row) => percent(row.percent_linked) },
    {
      key: "type_complete", label: "Meeting the rules", sortable: true, optional: true, help: withCountingHelp(COMPLETE_HELP, counting),
      render: (row) => percent(row.rules?.percent_complete ?? null),
    },
    { key: "type_excepted", label: "Excepted", sortable: true, optional: true, render: (row) => (row.rules && row.rules.applicable > 0 ? row.rules.excepted : "—") },
    { key: "type_incomplete", label: "Incomplete", sortable: true, optional: true, render: (row) => (row.rules && row.rules.applicable > 0 ? row.rules.incomplete : "—") },
    ...(rulesOn
      ? [{
          key: "actions", label: <span className="sr-only">Actions</span>,
          render: (row: TypeCoverage) => (row.rules && row.rules.applicable > 0
            ? <ActionMenu triggerLabel={`Actions for ${row.label}`} items={[{ label: "Show record status", onSelect: () => onShowStatus(row.artefact_type) }]} />
            : null),
        }]
      : []),
  ];
  const shown = useOptionalColumns("traceability_coverage_types", columns, { empty: types.length === 0 });
  return (
    <section className="card stack" aria-label="Record types">
      <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
        <h2 style={{ margin: 0 }}>Record types</h2>
        {shown.chooser}
      </div>
      <FilteredRows
        sectionKey="traceability.coverageTypes" rows={types} noun="record types" search={search} onSearch={setSearch}
        searchPlaceholder="Search by record type" searchText={(row) => [row.label]}
        choices={[{
          key: "gap", label: "Coverage gap", help: gaps.map((key) => GAP_HELP[key]).join("\n"), allLabel: "All record types",
          options: gaps.map((key) => ({ value: key, label: GAP_LABEL[key] })), value: gap, onChange: setGap, of: gapsOf,
        }]}
      >
        {(matching) => (
          <DirectoryTable
            ariaLabel="Coverage by record type" columns={shown.columns} rows={sortRows(matching, sort, values)} rowKey={(row) => row.artefact_type}
            sort={sort} onSort={(key) => setSort(cycleSort(sort, key as (typeof TYPE_KEYS)[number]))}
            emptyState={<p className="text-muted">The project holds no records to measure.</p>}
          />
        )}
      </FilteredRows>
    </section>
  );
}

const RULED_KEYS = ["type_label", "type_rules"] as const;

/** The record types the rules judge, for a project whose matrices are off and so has no coverage figures. */
function RuledTypesTable({ rules, onShowStatus }: { rules: EffectiveRule[]; onShowStatus: (artefactType: string) => void }) {
  const [sort, setSort] = useUrlSort(RULED_KEYS);
  const [search, setSearch] = useUrlText("type_search");
  const byType = new Map<string, { type: string; label: string; count: number }>();
  for (const rule of rules) {
    const row = byType.get(rule.source_type) ?? { type: rule.source_type, label: rule.source_type_label, count: 0 };
    byType.set(rule.source_type, { ...row, count: row.count + 1 });
  }
  type Row = { type: string; label: string; count: number };
  const columns: DirectoryColumn<Row>[] = [
    { key: "type_label", label: "Record type", sortable: true, minWidth: "10rem", render: (row) => <CellText lines={2}>{row.label}</CellText> },
    { key: "type_rules", label: "Rules", sortable: true, render: (row) => row.count },
    {
      key: "actions", label: <span className="sr-only">Actions</span>,
      render: (row) => <ActionMenu triggerLabel={`Actions for ${row.label}`} items={[{ label: "Show record status", onSelect: () => onShowStatus(row.type) }]} />,
    },
  ];
  return (
    <section className="card stack" aria-label="Record types">
      <h2 style={{ margin: 0 }}>Record types</h2>
      <FilteredRows
        sectionKey="traceability.ruledTypes" rows={[...byType.values()]} noun="record types" search={search} onSearch={setSearch}
        searchPlaceholder="Search by record type" searchText={(row) => [row.label]}
      >
        {(matching) => (
          <DirectoryTable
            ariaLabel="Record types with rules" columns={columns} rowKey={(row) => row.type}
            rows={sortRows(matching, sort, { type_label: (row) => row.label, type_rules: (row) => row.count })}
            sort={sort} onSort={(key) => setSort(cycleSort(sort, key as (typeof RULED_KEYS)[number]))}
            emptyState={<p className="text-muted">No traceability rule is in effect for this project.</p>}
          />
        )}
      </FilteredRows>
    </section>
  );
}

const MATRIX_KEYS = ["matrix_name", "matrix_total", "matrix_reach"] as const;

const reachText = (row: MatrixCoverage) =>
  row.columns.map((column) => `${column.label}: ${column.reached} of ${row.total} (${percent(column.percent_reached)})${column.inherited ? `, ${column.inherited} inherited` : ""}`).join("; ");

function MatrixCoverageTable({ matrices, counting }: { matrices: MatrixCoverage[]; counting: StatusCounting | null }) {
  const [sort, setSort] = useUrlSort(MATRIX_KEYS);
  const [search, setSearch] = useUrlText("matrix_search");
  const columns: DirectoryColumn<MatrixCoverage>[] = [
    { key: "matrix_name", label: "Matrix", sortable: true, minWidth: "10rem", render: (row) => <CellText lines={2}>{row.name}</CellText> },
    { key: "matrix_total", label: "First-column records", sortable: true, render: (row) => row.total },
    {
      key: "matrix_reach", label: "Reach", sortable: true, help: withCountingHelp(REACH_HELP, counting),
      render: (row) => (
        <CellText lines={3}>{row.problems.length > 0 ? `Unavailable: ${row.problems.join(" ")}` : reachText(row)}</CellText>
      ),
    },
  ];
  return (
    <section className="card stack" aria-label="Matrix coverage">
      <h2 style={{ margin: 0 }}>Matrices</h2>
      <FilteredRows
        sectionKey="traceability.coverageMatrices" rows={matrices} noun="matrices" search={search} onSearch={setSearch}
        searchPlaceholder="Search by matrix" searchText={(matrix) => [matrix.name]} searchAbove={DEFAULT_LIST_CAP}
      >
        {(matching) => (
          <DirectoryTable
            ariaLabel="Coverage by matrix" columns={columns}
            rows={sortRows(matching, sort, { matrix_name: (m) => m.name, matrix_total: (m) => m.total, matrix_reach: (m) => m.columns[0]?.percent_reached ?? null })}
            rowKey={(row) => row.matrix_id} sort={sort} onSort={(key) => setSort(cycleSort(sort, key as (typeof MATRIX_KEYS)[number]))}
            emptyState={<p className="text-muted">No matrix is in effect for this project.</p>}
          />
        )}
      </FilteredRows>
    </section>
  );
}

/** One part of the coverage, read on its own; nothing is read while matrices are off. */
function useCoveragePart(projectId: string, part: CoveragePart, on: boolean) {
  const [answer, setAnswer] = useState<Coverage | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const load = useCallback(async () => {
    if (!on) return setAnswer(null);
    setFailure(null);
    try {
      setAnswer(await matrixApi.coverage(projectId, part));
    } catch (err) {
      setFailure(toErrorMessage(err, "Coverage could not be loaded."));
    }
  }, [projectId, part, on]);
  useLoadOnChange(load, [projectId, part, on]);
  return { answer, failure, retry: () => void load() };
}

/** A coverage section that has no answer yet: its heading with a progress indicator, or why it failed and a retry. */
function PendingSection({ title, failure, onRetry }: { title: string; failure: string | null; onRetry: () => void }) {
  return (
    <section className="card stack" aria-label={title}>
      <h2 style={{ margin: 0 }}>{title}</h2>
      {failure ? <LoadFailed message={failure} onRetry={onRetry} /> : <Spinner label={`Measuring ${title.toLowerCase()}. A large project can take a minute or more…`} />}
    </section>
  );
}

/**
 * @param projectId The project.
 * @param rulesOn Whether traceability rules are in effect.
 * @param matricesOn Whether traceability matrices are in effect.
 */
export function CoverageTab({ projectId, rulesOn, matricesOn }: { projectId: string; rulesOn: boolean; matricesOn: boolean }) {
  const types = useCoveragePart(projectId, "types", matricesOn);
  const matrices = useCoveragePart(projectId, "matrices", matricesOn);
  const [statusType, setStatusType] = useUrlText("type");
  // The coverage names the record types; the rules do where there is no coverage, and sooner than it for a chosen type.
  const rulesNeeded = rulesOn && (!matricesOn || statusType !== "");
  const [rules, setRules] = useState<EffectiveRule[] | null>(null);
  const [failure, setFailure] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!rulesNeeded) return;
    setFailure(null);
    try {
      setRules((await ruleApi.list(projectId)).rules.filter(asksNow));
    } catch (err) {
      setFailure(toErrorMessage(err, "The rules could not be loaded."));
    }
  }, [projectId, rulesNeeded]);
  useLoadOnChange(load, [projectId, rulesNeeded]);

  const statusLabel = types.answer?.types.find((t) => t.artefact_type === statusType)?.label
    ?? rules?.find((rule) => rule.source_type === statusType)?.source_type_label;
  const statusShown = rulesOn && statusType !== "" && statusLabel !== undefined;

  // Opening the page at an address, or going back to it, leaves the scroll position to the browser.
  const opened = useNavigationType() === NavigationType.Pop;
  const statusRegion = useRef<HTMLDivElement>(null);
  const seen = useRef(opened ? statusType : "");
  useEffect(() => {
    if (!statusShown || seen.current === statusType) return;
    seen.current = statusType;
    statusRegion.current?.scrollIntoView({ block: "start" });
  }, [statusShown, statusType]);

  return (
    <div className="stack">
      <CountingNotice leftOut={types.answer?.links_left_out || matrices.answer?.links_left_out} />
      {matricesOn && (types.answer
        ? (
          <TypesTable
            types={types.answer.types} projectId={projectId} counting={types.answer.cross_project_counting} rulesOn={rulesOn}
            onShowStatus={setStatusType}
          />
        )
        : <PendingSection title="Record types" failure={types.failure} onRetry={types.retry} />)}
      {rulesNeeded && failure && <LoadFailed message={failure} onRetry={() => void load()} />}
      {rulesNeeded && !rules && !failure && <Spinner />}
      {rulesOn && !matricesOn && rules && <RuledTypesTable rules={rules} onShowStatus={setStatusType} />}
      {statusShown && (
        <div ref={statusRegion}>
          <RecordStatusView key={statusType} projectId={projectId} artefactType={statusType} label={statusLabel} />
        </div>
      )}
      {matricesOn && (matrices.answer
        ? <MatrixCoverageTable matrices={matrices.answer.matrices} counting={matrices.answer.cross_project_counting} />
        : <PendingSection title="Matrices" failure={matrices.failure} onRetry={matrices.retry} />)}
    </div>
  );
}
