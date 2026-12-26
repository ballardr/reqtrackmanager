/**
 * Module: modules/traceability/CoverageTab
 *
 * The Coverage tab of the Traceability page: how complete the project's links are. With matrices on it shows orphans and
 * rule standing per record type and how far each matrix's first column reaches; with rules on it lists each rule's
 * results and opens the status of a type's records.
 *
 * Responsibilities:
 * - Link an orphan count to that type's list narrowed to orphans.
 * - Open a rule's results and a type's record status (`?type=`).
 * - Count excepted records apart from complete ones.
 *
 * Design decisions:
 * - With matrices off there is no coverage read, so the record types offered are those the rules judge.
 * - Record types, rules and matrices are read separately and each is shown when it arrives, with its own progress
 *   indicator and retry: the two coverage reads are computed from every link of the project and take seconds on a large one.
 *
 * Dependencies: `matrixApi.coverage`, `ruleApi`, `RecordStatusView`, `RuleCountsDialog`.
 */
import { useCallback, useState } from "react";
import { Link } from "react-router-dom";

import { ActionMenu } from "../../components/ActionMenu";
import { Badge } from "../../components/Badge";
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
import { useUrlSort, useUrlText } from "../../hooks/useUrlFilter";
import { sortRows, type SortValue } from "../../utils/sortRows";
import { getArtefactListPath } from "../artefactPaths";
import { CountingNotice } from "./CountingNotice";
import { RecordStatusView } from "./RecordStatusView";
import { RuleCountsDialog } from "./RuleCountsDialog";
import {
  RULE_LEVEL_LABEL,
  RULE_LEVEL_TONE,
  type Coverage,
  type EffectiveRule,
  type MatrixCoverage,
  type TypeCoverage,
} from "./ruleTypes";
import { matrixApi, ruleApi, type CoveragePart } from "./traceabilityApi";

const percent = (value: number | null) => (value === null ? "—" : `${value}%`);

const TYPE_KEYS = ["type_label", "type_total", "type_orphans", "type_linked", "type_complete", "type_excepted", "type_incomplete"] as const;

function TypesTable({
  types, projectId, canShowStatus, onShowStatus,
}: { types: TypeCoverage[]; projectId: string; canShowStatus: boolean; onShowStatus: (artefactType: string) => void }) {
  const [sort, setSort] = useUrlSort(TYPE_KEYS);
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
    { key: "type_complete", label: "Meeting the rules", sortable: true, optional: true, render: (row) => percent(row.rules?.percent_complete ?? null) },
    { key: "type_excepted", label: "Excepted", sortable: true, optional: true, render: (row) => (row.rules && row.rules.applicable > 0 ? row.rules.excepted : "—") },
    { key: "type_incomplete", label: "Incomplete", sortable: true, optional: true, render: (row) => (row.rules && row.rules.applicable > 0 ? row.rules.incomplete : "—") },
    ...(canShowStatus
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
      {/* filter-not-needed: one row per record type */}
      <DirectoryTable
        ariaLabel="Coverage by record type" columns={shown.columns} rows={sortRows(types, sort, values)} rowKey={(row) => row.artefact_type}
        sort={sort} onSort={(key) => setSort(cycleSort(sort, key as (typeof TYPE_KEYS)[number]))}
        emptyState={<p className="text-muted">The project holds no records to measure.</p>}
      />
    </section>
  );
}

const RULE_KEYS = ["rule_name", "rule_level", "rule_type"] as const;

function RuleResultsTable({
  rules, onResults, onShowStatus,
}: { rules: EffectiveRule[]; onResults: (rule: EffectiveRule) => void; onShowStatus: (artefactType: string) => void }) {
  const [sort, setSort] = useUrlSort(RULE_KEYS);
  const [search, setSearch] = useUrlText("rule_search");
  const columns: DirectoryColumn<EffectiveRule>[] = [
    { key: "rule_name", label: "Rule", sortable: true, minWidth: "10rem", render: (rule) => <CellText lines={2}>{rule.name}</CellText> },
    { key: "rule_type", label: "Record type", sortable: true, render: (rule) => <CellText lines={2}>{rule.source_type_label}</CellText> },
    { key: "rule_level", label: "Level", sortable: true, render: (rule) => <Badge tone={RULE_LEVEL_TONE[rule.level]}>{RULE_LEVEL_LABEL[rule.level]}</Badge> },
    {
      key: "actions", label: <span className="sr-only">Actions</span>,
      render: (rule) => (
        <ActionMenu
          triggerLabel={`Actions for ${rule.name}`}
          items={[
            { label: "Show results", onSelect: () => onResults(rule) },
            { label: "Show record status", onSelect: () => onShowStatus(rule.source_type) },
          ]}
        />
      ),
    },
  ];
  return (
    <section className="card stack" aria-label="Rules">
      <h2 style={{ margin: 0 }}>Rules</h2>
      <FilteredRows
        sectionKey="traceability.coverageRules" rows={rules} noun="rules" search={search} onSearch={setSearch}
        searchPlaceholder="Search by rule or record type" searchText={(rule) => [rule.name, rule.source_type_label]} searchAbove={DEFAULT_LIST_CAP}
      >
        {(matching) => (
          <DirectoryTable
            ariaLabel="Rules in effect" columns={columns}
            rows={sortRows(matching, sort, { rule_name: (r) => r.name, rule_type: (r) => r.source_type_label, rule_level: (r) => RULE_LEVEL_LABEL[r.level] })}
            rowKey={(rule) => rule.id} sort={sort} onSort={(key) => setSort(cycleSort(sort, key as (typeof RULE_KEYS)[number]))}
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

function MatrixCoverageTable({ matrices }: { matrices: MatrixCoverage[] }) {
  const [sort, setSort] = useUrlSort(MATRIX_KEYS);
  const [search, setSearch] = useUrlText("matrix_search");
  const columns: DirectoryColumn<MatrixCoverage>[] = [
    { key: "matrix_name", label: "Matrix", sortable: true, minWidth: "10rem", render: (row) => <CellText lines={2}>{row.name}</CellText> },
    { key: "matrix_total", label: "First-column records", sortable: true, render: (row) => row.total },
    {
      key: "matrix_reach", label: "Reach", sortable: true,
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
  const [rules, setRules] = useState<EffectiveRule[] | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [statusType, setStatusType] = useUrlText("type");
  const [results, setResults] = useState<EffectiveRule | null>(null);

  const load = useCallback(async () => {
    setFailure(null);
    try {
      const found = rulesOn ? await ruleApi.list(projectId) : null;
      setRules(found ? found.rules.filter((rule) => rule.enabled && !rule.hidden) : []);
    } catch (err) {
      setFailure(toErrorMessage(err, "Coverage could not be loaded."));
    }
  }, [projectId, rulesOn]);
  useLoadOnChange(load, [projectId, rulesOn]);

  if (failure && !rules) return <LoadFailed message={failure} onRetry={() => void load()} />;
  if (!rules) return <Spinner />;
  const statusLabel = types.answer?.types.find((t) => t.artefact_type === statusType)?.label
    ?? rules.find((rule) => rule.source_type === statusType)?.source_type_label;

  return (
    <div className="stack">
      <CountingNotice projectId={projectId} counting={(types.answer ?? matrices.answer)?.cross_project_counting} />
      {matricesOn && (types.answer
        ? <TypesTable types={types.answer.types} projectId={projectId} canShowStatus={rulesOn} onShowStatus={setStatusType} />
        : <PendingSection title="Record types" failure={types.failure} onRetry={types.retry} />)}
      {rulesOn && <RuleResultsTable rules={rules} onResults={setResults} onShowStatus={setStatusType} />}
      {rulesOn && statusType && statusLabel && (
        <RecordStatusView key={statusType} projectId={projectId} artefactType={statusType} label={statusLabel} />
      )}
      {matricesOn && (matrices.answer
        ? <MatrixCoverageTable matrices={matrices.answer.matrices} />
        : <PendingSection title="Matrices" failure={matrices.failure} onRetry={matrices.retry} />)}
      {results && <RuleCountsDialog projectId={projectId} ruleId={results.id} ruleName={results.name} sourceType={results.source_type} onClose={() => setResults(null)} />}
    </div>
  );
}
