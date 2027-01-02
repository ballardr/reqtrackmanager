/**
 * Module: modules/decisions/comparisons/EvaluatorValues
 *
 * What each evaluator gave one option under one criterion, with the reasons, for moderation and for reading a version.
 *
 * External dependencies: `DirectoryTable`, `PartReferences`.
 */
import { useState } from "react";

import { CellText } from "../../../components/CellText";
import { DirectoryTable } from "../../../components/DirectoryTable";
import { FilteredRows } from "../../../components/FilteredRows";
import { MarkdownSummary } from "../../../components/MarkdownSummary";
import { cycleSort, type SortState } from "../../../components/sortState";
import { sortRows } from "../../../utils/sortRows";
import { PartReferenceList } from "./PartReferences";
import { evaluatorValueText } from "./partText";
import type { EvaluatorValue } from "./partTypes";

const SEARCH_ABOVE = 10;

/** Why a value is not counted, or null for one that is. */
function exception(value: EvaluatorValue): string | null {
  if (value.is_proposed) return "Proposed by AI, not confirmed";
  return value.is_counted ? null : "Withdrawn, not counted";
}

/**
 * @param values What each evaluator gave.
 * @param unit The unit of a number.
 * @param nameOf The name of an evaluator.
 * @param projectId The comparison's project, for the links to evidence.
 */
export function EvaluatorValues({ values, unit, nameOf, projectId }: {
  values: EvaluatorValue[]; unit: string | null; nameOf: (evaluatorId: string) => string; projectId: string;
}) {
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<SortState | null>(null);
  return (
    <FilteredRows
      sectionKey="evaluator-values" rows={values} noun="evaluators" search={search} onSearch={setSearch} searchAbove={SEARCH_ABOVE}
      searchPlaceholder="Search by evaluator or rationale" searchText={(v) => [nameOf(v.evaluator_id), v.rationale ?? ""]}
    >
      {(matching) => (
        <DirectoryTable
          ariaLabel="Values of the evaluators" rowKey={(v) => v.evaluator_id} sort={sort} onSort={(key) => setSort(cycleSort(sort, key))}
          emptyState={<p className="text-muted">No evaluator gave a value.</p>}
          rows={sortRows(matching, sort, {
            evaluator: (v) => nameOf(v.evaluator_id), value: (v) => { const figure = v.score ?? v.number_value; return figure === null ? evaluatorValueText(v) : Number(figure); }, rationale: (v) => v.rationale,
          })}
          columns={[
            { key: "evaluator", label: "Evaluator", sortable: true, render: (v) => <CellText lines={2}>{nameOf(v.evaluator_id)}</CellText> },
            {
              key: "value", label: "Value", sortable: true,
              render: (v) => <>{v.text_value ? <MarkdownSummary text={v.text_value} math lines={6} /> : evaluatorValueText(v, unit)}{exception(v) && <CellText lines={2} className="text-muted">{exception(v)}</CellText>}</>,
            },
            {
              key: "rationale", label: "Rationale", sortable: true,
              render: (v) => (
                <>
                  {v.rationale ? <MarkdownSummary text={v.rationale} math lines={4} /> : "–"}
                  <PartReferenceList references={v.evidence} hidden={v.hidden_evidence} projectId={projectId} />
                </>
              ),
            },
          ]}
        />
      )}
    </FilteredRows>
  );
}
