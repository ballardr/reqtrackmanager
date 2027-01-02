/**
 * Module: modules/decisions/comparisons/CriteriaTable
 *
 * The evaluation criteria with what each counts, for reading: the criteria of a version, and those of a comparison whose weights
 * the reader may not change.
 *
 * External dependencies: `DirectoryTable`, `FilteredRows`.
 */
import { useState } from "react";

import { CellText } from "../../../components/CellText";
import { DirectoryTable } from "../../../components/DirectoryTable";
import { FilteredRows } from "../../../components/FilteredRows";
import { MarkdownSummary } from "../../../components/MarkdownSummary";
import { cycleSort, type SortState } from "../../../components/sortState";
import { sortRows } from "../../../utils/sortRows";
import { mandatoryText } from "./criterionSettings";
import { CriterionName } from "./EnforcedCriteria";
import { amount, CRITERION_TYPE_LABEL } from "./types";
import type { Criterion } from "./types";

const SEARCH_ABOVE = 10;

/**
 * @param criteria The criteria in order.
 * @param onOpen Opens a criterion; left out where its name is plain text.
 */
export function CriteriaTable({ criteria, onOpen }: { criteria: Criterion[]; onOpen?: (criterion: Criterion) => void }) {
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<SortState | null>(null);
  return (
    <FilteredRows
      sectionKey="comparison-criteria" rows={criteria} noun="criteria" search={search} onSearch={setSearch} searchAbove={SEARCH_ABOVE}
      searchPlaceholder="Search by criterion" searchText={(c) => [c.label, c.description ?? "", c.importance_rationale ?? ""]}
    >
      {(matching) => (
        <DirectoryTable
          ariaLabel="Evaluation criteria" rowKey={(c) => c.id} sort={sort} onSort={(key) => setSort(cycleSort(sort, key))} onRowClick={onOpen}
          emptyState={<p className="text-muted">This comparison has no evaluation criteria yet.</p>}
          rows={sortRows(matching, sort, {
            criterion: (c) => c.label, type: (c) => CRITERION_TYPE_LABEL[c.criterion_type], mandatory: mandatoryText, share: (c) => c.share, reason: (c) => c.importance_rationale,
          })}
          columns={[
            { key: "criterion", label: "Criterion", sortable: true, render: (c) => <CriterionName criterion={c}><CellText lines={3}>{c.label}</CellText></CriterionName> },
            { key: "type", label: "Type", sortable: true, render: (c) => CRITERION_TYPE_LABEL[c.criterion_type] },
            { key: "mandatory", label: "Mandatory", sortable: true, render: mandatoryText },
            { key: "share", label: "Share of the weight", sortable: true, render: (c) => (c.share === null ? "—" : `${amount(c.share, 1)}%`) },
            {
              key: "reason", label: "Reason", sortable: true,
              render: (c) => (c.importance_rationale ? <MarkdownSummary text={c.importance_rationale} math lines={2} /> : "—"),
            },
          ]}
        />
      )}
    </FilteredRows>
  );
}
