/**
 * Module: modules/decisions/comparisons/ResultTable
 *
 * The options in the order of a result, with what keeps an option without a rank in words: the criterion it does not meet, or those
 * without a value. The stored result, a version's and a trial result that is not saved are drawn by it, so they read alike.
 *
 * Design decisions:
 * - A comparison can hold a thousand options, so the table shows a first part and offers the rest.
 * - Ruled-out options are left out until the person asks for them, because they are not candidates any more. The choice states how many
 *   there are, and one that still sets the best or worst number for the others is named, so their effect is never hidden.
 *
 * External dependencies: `DirectoryTable`, `FilteredRows`, `FilterCheckbox`.
 */
import { useState } from "react";

import { Badge } from "../../../components/Badge";
import { CellText } from "../../../components/CellText";
import { DirectoryTable } from "../../../components/DirectoryTable";
import { FilteredRows } from "../../../components/FilteredRows";
import { FilterCheckbox } from "../../../components/FilterPanel";
import { Notice } from "../../../components/Notice";
import { cycleSort, type SortState } from "../../../components/sortState";
import type { AssessmentScale } from "../../../utils/assessment";
import { sortRows } from "../../../utils/sortRows";
import { COMPARISONS_HELP } from "./help";
import { totalText } from "./matrixModel";
import { OPTION_STATE_LABEL } from "./types";
import type { OptionState } from "./types";

const SHOWN = 50;
const SEARCH_ABOVE = 10;
/** Criteria named in a reason before the rest become a count. */
const NAMED = 3;

export interface ResultRow {
  id: string;
  label: string;
  isRecommended: boolean;
  state: OptionState;
  rank: number | null;
  total: number | string | null;
  /** Names of the criteria without a value, and of the mandatory ones it does not meet. */
  missing: string[];
  failed: string[];
  /** The stored rank a trial result is compared with; left out for a stored result. */
  was?: number | null;
}

/** A Number criterion scored by order whose best or worst number only ruled-out options have; names as they are shown. */
export interface ResultExtreme {
  criterion: string;
  options: string[];
}

/** Names in a sentence: the first few, then how many more. */
function named(names: string[]): string {
  const rest = names.length - NAMED;
  const first = names.slice(0, NAMED).map((name) => `"${name}"`).join(", ");
  return rest > 0 ? `${first} and ${rest} more` : first;
}

/** Why an option has no rank, or null for one that has. */
function reasonOf({ failed, missing }: ResultRow): string | null {
  if (failed.length > 0) return `Does not meet ${named(failed)}`;
  return missing.length > 0 ? `No value for ${named(missing)}` : null;
}

/**
 * @param label The table's accessible name.
 * @param rows The options, the ranked ones first.
 * @param scale The comparison's lowest and highest score, which the totals are on.
 * @param extremes Where the other options are scored against the number of a ruled-out one.
 */
export function ResultTable({ label, rows, scale, extremes = [] }: {
  label: string; rows: ResultRow[]; scale: AssessmentScale; extremes?: ResultExtreme[];
}) {
  const [withRuledOut, setWithRuledOut] = useState(false);
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<SortState | null>(null);
  const [shown, setShown] = useState(SHOWN);
  // A recommended option stays in view whatever its state.
  const isLeftOut = (row: ResultRow) => row.state === "ruled_out" && !row.isRecommended;
  const ruledOut = rows.filter(isLeftOut).length;
  const listed = withRuledOut ? rows : rows.filter((row) => !isLeftOut(row));
  return (
    <>
    {extremes.map(({ criterion, options }) => (
      <Notice key={criterion} title={`Scored against a ruled-out option: ${criterion}`}>
        The best or worst number is that of {named(options)}. The other options are scored against it.
      </Notice>
    ))}
    <FilteredRows
      toolbar={ruledOut > 0 && (
        <FilterCheckbox label={`Show ruled-out options (${ruledOut})`} help={COMPARISONS_HELP.showRuledOut} checked={withRuledOut} onChange={setWithRuledOut} />
      )}
      sectionKey="comparison-result" rows={listed} noun="options" search={search} onSearch={setSearch} searchAbove={SEARCH_ABOVE}
      searchPlaceholder="Search by option" searchText={(row) => [row.label]}
    >
      {(matching) => (
        <DirectoryTable
          ariaLabel={label} rowKey={(row) => row.id} sort={sort} onSort={(key) => setSort(cycleSort(sort, key))}
          emptyState={<p className="text-muted">{ruledOut > 0 ? "Every option is ruled out. Select \"Show ruled-out options\" to list them." : "This comparison has no options yet."}</p>}
          total={matching.length} onLoadMore={() => setShown((now) => now + SHOWN)}
          rows={sortRows(matching, sort, { rank: (row) => row.rank, option: (row) => row.label, total: (row) => (row.total === null ? null : Number(row.total)) })
            .slice(0, shown)}
          columns={[
            {
              key: "rank", label: "Rank", sortable: true,
              render: (row) => (
                <>
                  {row.state === "ruled_out" ? <Badge tone="danger">{OPTION_STATE_LABEL.ruled_out}</Badge> : row.rank ?? OPTION_STATE_LABEL[row.state]}
                  {row.was !== undefined && row.was !== row.rank && <span className="text-muted"> (was {row.was ?? "not ranked"})</span>}
                </>
              ),
            },
            {
              key: "option", label: "Option", sortable: true,
              render: (row) => (
                <>
                  <CellText lines={3}>{row.label}</CellText>
                  {row.isRecommended && <Badge tone="accent">Recommended</Badge>}
                  {reasonOf(row) && <CellText lines={3} className="text-muted">{reasonOf(row)}</CellText>}
                </>
              ),
            },
            { key: "total", label: "Total", help: COMPARISONS_HELP.total, sortable: true, render: (row) => totalText(row.total, scale) },
          ]}
        />
      )}
    </FilteredRows>
    </>
  );
}
