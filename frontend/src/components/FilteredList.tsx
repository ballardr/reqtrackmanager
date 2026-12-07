/**
 * Module: components/FilteredList
 *
 * The one layout of a list inside an administration panel or a dialog (Users, Groups, Members, history lists) that has a
 * search box and, usually, filter fields (docs/ux-style-guide.md, "Pattern: filter panel placement"). It chooses between
 * two arrangements by the width of its own box, never the window's, so a panel narrowed by the administration menu
 * switches as well:
 *
 *  - With room, the filters are a side card (`FilterPanel`: title, result count, search, each field labelled) in the
 *    right column, the list and its controls in the left.
 *  - Without room, one toolbar sits above the list: the search and result count on the left, a Filters button (with the
 *    number of filters in use) that opens the fields in a popover, and the list's controls (`toolbar`) on the right; each
 *    filter in use is shown below as a chip that removes it.
 *
 * Responsibilities: measure the room, draw either arrangement, show the chips. The caller owns every filter's state and
 * the list.
 *
 * Design decisions:
 * - A list with a search box and no filter fields (`filters` absent) always uses the toolbar: a side card holding one
 *   field takes the table's width for nothing.
 * - The switch happens at `SIDE_MIN_WIDTH_PX`: the list's own room (a two-line table stacks as cards under 49rem) plus the
 *   side card and its gap.
 * - A filter is a chip only when it differs from its default; the caller lists those in `activeFilters`.
 *
 * Dependencies: `FilterPanel`, `Popover`, `useContainerWidth`.
 */
import { SlidersHorizontal, X } from "lucide-react";
import { useRef, useState, type ReactNode } from "react";

import { useContainerWidth } from "../hooks/useContainerWidth";
import { t } from "../i18n/strings";
import { badgeClassName } from "./badgeClassName";
import { CellText } from "./CellText";
import { FilterPanel } from "./FilterPanel";
import { Popover } from "./Popover";
import { ResultCount } from "./ResultCount";

const strings = t();

/** The least width of the list's box that has room for a side card: 49rem of table, 15rem of card and a gap. */
export const SIDE_MIN_WIDTH_PX = 1040;

/** One filter that differs from its default, shown as a chip that removes it. */
export interface ActiveFilter {
  key: string;
  /** What the filter is, in words ("Role: Administrator", "No two-factor sign-in"). */
  label: string;
  /** Returns the filter to its default. */
  onRemove: () => void;
}

/**
 * @param sectionKey Names the list's filters; unique per list.
 * @param total The unfiltered count; with it the result count is shown. `matching` defaults to it.
 * @param matching The count after the search and filters.
 * @param search / onSearchChange The search text and its change handler; omit both for a list with no search.
 * @param searchPlaceholder / searchAriaLabel The search box's placeholder and accessible name (the placeholder by default).
 * @param filters The filter fields (`FilterSelect`, `FilterCheckbox`, `FilterField`); omit for a list with search only.
 * @param activeFilters The filters that differ from their default, one chip each.
 * @param onClearFilters Returns every filter to its default in one change; a "Clear all filters" button follows two or more chips.
 * @param toolbar The list's own controls (export menu, column chooser, Add), at the right of the toolbar or above the list.
 * @param children The list.
 */
export function FilteredList({
  sectionKey, total, matching, search, onSearchChange, searchPlaceholder, searchAriaLabel, filters, activeFilters = [], onClearFilters, toolbar, children,
}: {
  sectionKey: string;
  total?: number;
  matching?: number;
  search?: string;
  onSearchChange?: (value: string) => void;
  searchPlaceholder?: string;
  searchAriaLabel?: string;
  filters?: ReactNode;
  activeFilters?: ActiveFilter[];
  onClearFilters?: () => void;
  toolbar?: ReactNode;
  children: ReactNode;
}) {
  const [ref, width] = useContainerWidth<HTMLDivElement>();
  const hasFields = filters != null;
  const side = hasFields && width !== null && width >= SIDE_MIN_WIDTH_PX;

  return (
    <div ref={ref} className="stack filtered-list" data-mode={side ? "side" : "bar"}>
      {side ? (
        <div className="filtered-list__side">
          <div className="stack filtered-list__main">
            {toolbar && <div className="row filtered-list__controls">{toolbar}</div>}
            {children}
          </div>
          <FilterPanel
            sectionKey={sectionKey} total={total} matching={matching}
            search={search} onSearchChange={onSearchChange} searchPlaceholder={searchPlaceholder} searchAriaLabel={searchAriaLabel}
          >
            {filters}
          </FilterPanel>
        </div>
      ) : (
        <>
          <FilterBar
            total={total} matching={matching}
            search={search} onSearchChange={onSearchChange} searchPlaceholder={searchPlaceholder} searchAriaLabel={searchAriaLabel}
            filters={filters} activeFilters={activeFilters} onClearFilters={onClearFilters} toolbar={toolbar}
          />
          {children}
        </>
      )}
    </div>
  );
}

/** The toolbar above a list with no room for a side card (see `FilteredList`). */
function FilterBar({
  total, matching, search, onSearchChange, searchPlaceholder, searchAriaLabel, filters, activeFilters, onClearFilters, toolbar,
}: {
  total?: number;
  matching?: number;
  search?: string;
  onSearchChange?: (value: string) => void;
  searchPlaceholder?: string;
  searchAriaLabel?: string;
  filters?: ReactNode;
  activeFilters: ActiveFilter[];
  onClearFilters?: () => void;
  toolbar?: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const hasFields = filters != null;
  return (
    <div className="stack filtered-list__bar" style={{ gap: "var(--space-2)" }}>
      <div className="row filtered-list__toolbar">
        <div className="row filtered-list__find">
          {onSearchChange && (
            <input
              className="input filtered-list__search"
              placeholder={searchPlaceholder}
              aria-label={searchAriaLabel ?? searchPlaceholder}
              value={search ?? ""}
              onChange={(e) => onSearchChange(e.target.value)}
            />
          )}
          {total !== undefined && <ResultCount matching={matching ?? total} total={total} />}
        </div>
        <div className="row filtered-list__controls">
          {hasFields && (
            <button
              ref={buttonRef} type="button" className={`btn${activeFilters.length > 0 ? " btn-marked" : ""}`}
              aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen((o) => !o)}
            >
              <SlidersHorizontal size={16} aria-hidden="true" />
              {strings.common.filtersButton(activeFilters.length)}
            </button>
          )}
          {toolbar}
        </div>
      </div>
      {open && hasFields && (
        <Popover anchorRef={buttonRef} title={strings.common.filtersPopoverTitle} fit onClose={() => setOpen(false)}>
          <div className="stack">{filters}</div>
        </Popover>
      )}
      {activeFilters.length > 0 && (
        <ul className="filtered-list__chips" aria-label={strings.common.activeFiltersLabel}>
          {activeFilters.map((filter) => (
            <li key={filter.key}>
              <button
                type="button" className={badgeClassName(undefined, "badge--rich filter-chip")}
                aria-label={strings.common.removeActiveFilter(filter.label)} onClick={filter.onRemove}
              >
                <CellText maxWidth="20rem">{filter.label}</CellText>
                <X size={12} aria-hidden="true" />
              </button>
            </li>
          ))}
          {activeFilters.length > 1 && onClearFilters && (
            <li>
              <button type="button" className="btn btn-sm" onClick={onClearFilters}>
                {strings.common.clearActiveFilters}
              </button>
            </li>
          )}
        </ul>
      )}
    </div>
  );
}
