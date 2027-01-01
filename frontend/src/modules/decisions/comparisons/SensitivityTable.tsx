/**
 * Module: modules/decisions/comparisons/SensitivityTable
 *
 * How far the share of each weight can move, the others keeping their proportions, before the result changes: the answer to "how
 * certain is this result?".
 *
 * Design decisions: the criteria whose weight needs the smallest move stand first, because they decide how certain the result is.
 *
 * External dependencies: `DirectoryTable`.
 */
import { useState } from "react";

import { CellText } from "../../../components/CellText";
import { DirectoryTable } from "../../../components/DirectoryTable";
import { FilteredRows } from "../../../components/FilteredRows";
import { cycleSort, type SortState } from "../../../components/sortState";
import { sortRows } from "../../../utils/sortRows";
import { amount } from "./types";
import type { CriterionSensitivity } from "./types";

const SEARCH_ABOVE = 10;
const percent = (share: number) => `${amount(share, 1)}%`;

/**
 * @param label The table's accessible name.
 * @param rows One entry per weighted criterion.
 * @param criterionName / optionName The name of a criterion or an option.
 */
export function SensitivityTable({ label, rows, criterionName, optionName }: {
  label: string;
  rows: CriterionSensitivity[];
  criterionName: (id: string) => string;
  optionName: (id: string) => string;
}) {
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<SortState | null>(null);
  const near = (row: CriterionSensitivity) => (row.change === null ? Number.POSITIVE_INFINITY : Math.abs(row.change));
  const edge = (share: number | null, option: string | null) => (
    share === null ? <span className="text-muted">Never</span> : (
      <>
        {percent(share)}
        {option && <CellText lines={2} className="text-muted">{`Same total as ${optionName(option)}`}</CellText>}
      </>
    )
  );
  return (
    <FilteredRows
      sectionKey="comparison-sensitivity" rows={rows} noun="criteria" search={search} onSearch={setSearch} searchAbove={SEARCH_ABOVE}
      searchPlaceholder="Search by criterion" searchText={(row) => [criterionName(row.criterion_id)]}
    >
      {(matching) => (
        <DirectoryTable
          ariaLabel={label} rowKey={(row) => row.criterion_id} sort={sort} onSort={(key) => setSort(cycleSort(sort, key))} emptyState={null}
          rows={sortRows([...matching].sort((a, b) => near(a) - near(b)), sort, {
            criterion: (row) => criterionName(row.criterion_id), share: (row) => row.share, lower: (row) => row.lower, upper: (row) => row.upper,
          })}
          columns={[
            { key: "criterion", label: "Criterion", sortable: true, render: (row) => <CellText lines={2}>{criterionName(row.criterion_id)}</CellText> },
            { key: "share", label: "Share now", sortable: true, render: (row) => percent(row.share) },
            { key: "lower", label: "Changes at or below", sortable: true, render: (row) => edge(row.lower, row.lower_option_id) },
            { key: "upper", label: "Changes at or above", sortable: true, render: (row) => edge(row.upper, row.upper_option_id) },
          ]}
        />
      )}
    </FilteredRows>
  );
}
