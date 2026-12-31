/**
 * Module: components/FilteredRows
 *
 * A search and filters over a list the browser holds whole, drawn in the shared arrangement (`FilteredList`), for a table
 * inside an administration panel (docs/ux-style-guide.md, "Pattern: filter panel placement").
 *
 * Responsibilities: match the rows, draw the search, filter fields, chips and count, and say when nothing matches. A list
 * with no rows draws the table alone, with its own empty state.
 *
 * Design decisions:
 * - The caller holds the search and each choice (`useUrlText`, `useUrlChoice`), so they live in the address under names the
 *   caller keeps unique on its page.
 * - `searchAbove` leaves the search out of a short read-out until it has more rows than that, so a page of several small
 *   tables is not a page of search boxes.
 *
 * Dependencies: `FilteredList`, `FilterSelect`.
 */
import type { ReactNode } from "react";

import { FilteredList, type ActiveFilter } from "./FilteredList";
import { FilterSelect } from "./FilterSelect";

/** One filter field: the choices offered and the value a row has. */
export interface RowChoice<Row> {
  key: string;
  label: string;
  /** What each choice means, one line per choice. */
  help?: string;
  /** The text of the choice that filters nothing. */
  allLabel: string;
  options: { value: string; label: string }[];
  /** The value in use, `""` for none. */
  value: string;
  /** Stores a value of `options`, or `""`. Its type is the caller's own set of values, which `options` keeps to. */
  onChange: (value: never) => void;
  /** The row's value, or its values where it can match several choices. */
  of: (row: Row) => string | readonly string[];
}

/**
 * @param sectionKey Names the list's filters; unique per list.
 * @param rows Every row.
 * @param noun What a row is, plural and lower case ("profiles"), for the no-match line.
 * @param search The search text.
 * @param onSearch Stores the search text.
 * @param searchPlaceholder What the search looks in ("Search by project or reason").
 * @param searchText The texts of a row the search looks in.
 * @param choices The filter fields; omit for a list with a search alone.
 * @param searchAbove Draw the search only for more rows than this; 0 by default.
 * @param toolbar The list's own controls (Add, the actions menu, the column chooser); drawn for a list with no rows too.
 * @param drawsNoMatch The children say themselves that nothing matches, for a list whose own controls stay on screen.
 * @param children Draws the table for the rows that match.
 */
export function FilteredRows<Row>({
  sectionKey, rows, noun, search, onSearch, searchPlaceholder, searchText, choices = [], searchAbove = 0, toolbar, drawsNoMatch = false, children,
}: {
  sectionKey: string;
  rows: Row[];
  noun: string;
  search: string;
  onSearch: (value: string) => void;
  searchPlaceholder: string;
  searchText: (row: Row) => readonly string[];
  choices?: RowChoice<Row>[];
  searchAbove?: number;
  toolbar?: ReactNode;
  drawsNoMatch?: boolean;
  children: (matching: Row[]) => ReactNode;
}) {
  if (rows.length <= searchAbove) {
    if (!toolbar) return <>{children(rows)}</>;
    return (
      <div className="stack filtered-list">
        <div className="row filtered-list__controls">{toolbar}</div>
        {children(rows)}
      </div>
    );
  }

  const wanted = search.trim().toLocaleLowerCase();
  const inUse = choices.filter((choice) => choice.value !== "");
  const matching = rows.filter((row) =>
    (wanted === "" || searchText(row).some((text) => text.toLocaleLowerCase().includes(wanted)))
    && inUse.every((choice) => {
      const held = choice.of(row);
      return typeof held === "string" ? held === choice.value : held.includes(choice.value);
    }),
  );
  const chips: ActiveFilter[] = inUse.map((choice) => ({
    key: choice.key,
    label: `${choice.label}: ${choice.options.find((option) => option.value === choice.value)?.label ?? choice.value}`,
    onRemove: () => choice.onChange("" as never),
  }));

  return (
    <FilteredList
      sectionKey={sectionKey} total={rows.length} matching={matching.length}
      search={search} onSearchChange={onSearch} searchPlaceholder={searchPlaceholder}
      toolbar={toolbar} activeFilters={chips} onClearFilters={() => inUse.forEach((choice) => choice.onChange("" as never))}
      filters={choices.length === 0 ? undefined : choices.map((choice) => (
        <FilterSelect
          key={choice.key} label={choice.label} help={choice.help} value={choice.value} allLabel={choice.allLabel}
          options={choice.options} onChange={(value: string) => choice.onChange(value as never)}
        />
      ))}
    >
      {matching.length === 0 && !drawsNoMatch
        ? <p className="text-muted">{`No ${noun} match the search${choices.length > 0 ? " and filters" : ""}.`}</p>
        : children(matching)}
    </FilteredList>
  );
}
