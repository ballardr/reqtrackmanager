/**
 * Module: components/DirectoryTable
 *
 * A thin `<table>` shell shared by every "directory" list (Org Users, Org Groups, Project Groups, Project Members,
 * Access Review); see docs/ux-style-guide.md "Pattern: directories at scale" and "Pattern: sortable column header".
 * It renders a caller-supplied, already filtered, sorted and paginated `rows` array with `SortableHeader` for
 * `sortable` columns and `LoadMoreButton` for `total`/`onLoadMore`; it only calls `onSort(key)` and the caller owns
 * `sort` and passes new `rows` back. The first column's cell can be a keyboard-operable `<button>` (`onRowClick`) or
 * `<Link>` (`rowHref`, which wins: a link is bookmarkable), never a bare `<tr onClick>`. `selection` adds a leading
 * checkbox column whose header box selects every selectable row on the page and reports the chosen keys.
 * A column can hold a floor width (`minWidth`, the Name column's 12rem: its text wraps beyond it and the other columns
 * give way first, and it stays at the left edge when the table scrolls sideways), drop when the table is narrow (`hideBelow`)
 * and be chosen by the person (`optional`, `defaultHidden`: see `useOptionalColumns`, which filters the columns
 * before they reach this table). Below 720px the rows stack as cards and each cell after the first is captioned with its
 * column's text label (`data-label`), since the header row is hidden. `rowAccent` draws the record type's accent stripe on each row. `alignTop` starts
 * every cell at the top of its row, for a table whose cells hold several lines each. `fixedWidth` gives a column of controls
 * one width on every row. A column with a `tier` makes the rows two lines high (`directoryLines`): outer cells span both
 * lines, tiered ones sit in pairs, a column drawn `under` another shares that column's cell and has no heading, the header
 * mirrors the rest, and each record is one `<tbody>`; such a table also stacks as cards when its own room is under 49rem (36rem with `compactLines`). `stackedSort` offers Sort by and Order fields above the table while its rows are
 * stacked and the header is hidden. `rowDetails` opens a panel in a row of its own directly under a record's row, starting
 * under a named column and spanning the rest (the settings of a row that has some; a table with lines does not take it). Excluded: a search box (`FilterPanel`'s own), `.side-grid` wrapping, an add slot and
 * any fetch or mutate logic.
 */
import { Fragment, useEffect, useId, useRef } from "react";
import type { CSSProperties, JSX, ReactNode } from "react";
import { Link } from "react-router-dom";

import type { RecordReferencesApi } from "../api/externalReferences";
import { placementsText, type RecordPlacementsApi } from "../api/placements";
import { useStrings } from "../context/TerminologyContext";
import { usePagePlacementsByType } from "../hooks/usePagePlacements";
import { usePageReferencesByType } from "../hooks/usePageReferences";

import { directoryLines, type LineCell } from "./directoryLines";
import { FieldHelp } from "./FieldHelp";
import { InlineCheckbox } from "./FormFields";
import { LoadMoreButton } from "./LoadMoreButton";
import { ReferencesCell } from "./ReferencesCell";
import { SortableHeader } from "./SortableHeader";
import type { SortState } from "./sortState";
import { StackedSort } from "./StackedSort";
import { Tooltip } from "./Tooltip";

/** Row selection for a bulk action: a leading column of checkboxes, with a box in the header that selects every row that can be. */
export interface DirectoryTableSelection<Row> {
  /** The keys (`rowKey`) of the selected rows. The caller owns the set. */
  selected: ReadonlySet<string>;
  /** Called with the new set when a box is ticked or cleared. */
  onChange: (next: Set<string>) => void;
  /** The box's accessible name for a row ("Select ELM-001"). */
  label: (row: Row) => string;
  /** A row that cannot be selected (another owner's record) shows no box; omit when every row can be. */
  selectable?: (row: Row) => boolean;
  /** The header box's accessible name (default "Select all rows"). */
  allLabel?: string;
}

export interface DirectoryColumn<Row> {
  key: string;
  label: ReactNode;
  /** Only for orderable columns (a name, a date), never a badge or actions column with no natural order
   * (style guide "Pattern: sortable column header"). */
  sortable?: boolean;
  /** A control that belongs to the column as a whole (a settings gear), drawn
   * beside the header text. It is a sibling of the sort button, not inside it,
   * so pressing it never changes the sort. */
  headerAction?: ReactNode;
  /** What a column that names a term, or whose scope is not evident from its heading, shows: a `(?)` beside the heading,
   * and beside the column's name above the table while the rows are stacked (`stackedSort`). Needs a text `label`. */
  help?: string;
  /** A CSS width (`"40%"`) for a column that should take a set share of the table; a column of long text
   * (a record's title) gets the room a short one (a badge) does not need. Applied to a plain header cell, so
   * it has no effect on a `sortable` column. */
  width?: string;
  render: (row: Row) => ReactNode;
  /** A width the column always has (a CSS length such as `"14rem"`), whatever its cells hold, from 721px up (the
   * stacked cards below take the width they are given): a column of controls (an actions column) or of selects
   * repeated down the rows, so each row's control is in the same place and the same size. */
  fixedWidth?: string;
  /** A floor width (a CSS length such as `"12rem"`) the column never shrinks below: the Name column's. The cell stays
   * at the left edge when the table scrolls sideways, so it needs a first column. */
  minWidth?: string;
  /** Places the column on one line of a two-line row. Columns with the same `slot` share a table column, one `upper` and
   * one `lower`; slots are ordered by number. A column without a `tier` spans both lines. */
  tier?: { slot: number; line: "upper" | "lower" };
  /** For a column without a `tier` in a two-line table: its cell starts level with the upper line instead of the middle of
   * the record, so a field, a tree row or a grip stands in line with the controls beside it. */
  alignTop?: boolean;
  /** The key of an outer column in whose cell this column's values are drawn, on the lower line, with no heading and so
   * no header sort or help of its own. For a few short marks that belong beside a name and explain themselves (a badge with
   * a tooltip). A `render` of `null` draws nothing. */
  under?: string;
  /** Drops the column while the table has less than 40rem of room (stacked cards below 720px keep every column), so
   * the columns that matter keep theirs. Ignored on a column with a `tier`. */
  hideBelow?: boolean;
  /** The person can show or hide this column (`useOptionalColumns`); a column that is not optional is always drawn. */
  optional?: boolean;
  /** An optional column that is off until the person chooses it. */
  defaultHidden?: boolean;
  /** The column's name in the column chooser when `label` is not plain text. */
  chooserLabel?: string;
}

/** The class and inline style a column's header and body cells share (floor width, fixed width, narrow-width drop and,
 * in a two-line table, whether the column stands outside the two lines). */
function cellProps<Row>(column: DirectoryColumn<Row>, outer = false): { className?: string; style?: CSSProperties } {
  const classes = [
    outer ? "directory-table-outer" : "", outer && column.alignTop ? "directory-table-outer--top" : "",
    column.minWidth ? "directory-table-floor" : "", column.hideBelow && !column.tier ? "directory-table-wide" : "",
    column.fixedWidth ? "directory-table-fixed" : "",
  ].filter(Boolean).join(" ");
  const style: Record<string, string> = {};
  if (column.minWidth) style.minWidth = column.minWidth;
  if (column.fixedWidth) style["--column-width"] = column.fixedWidth;
  return { className: classes || undefined, style: Object.keys(style).length > 0 ? (style as CSSProperties) : undefined };
}

/** The row ids on the page grouped by record type, for the Components column's read (one type unless the list mixes several). */
function placementIdsByType<Row>(
  rows: Row[],
  placements: { artefactType: string | ((row: Row) => string); rowId: (row: Row) => string; stored?: (row: Row) => boolean } | undefined,
): Record<string, string[]> {
  const found: Record<string, string[]> = {};
  if (!placements) return found;
  for (const row of rows) {
    if (placements.stored && !placements.stored(row)) continue;
    const type = typeof placements.artefactType === "string" ? placements.artefactType : placements.artefactType(row);
    (found[type] ??= []).push(placements.rowId(row));
  }
  return found;
}

/**
 * Renders `rows` as a `<table>` (see the module docstring). It owns no data: sorting, pagination and search stay
 * with the caller.
 */
export function DirectoryTable<Row>({
  ariaLabel,
  columns,
  rows,
  rowKey,
  sort = null,
  onSort,
  total,
  onLoadMore,
  onRowClick,
  rowHref,
  rowNotOpenableReason,
  emptyState,
  placements,
  selection,
  rowAccent,
  alignTop = false,
  compactLines = false,
  stackedSort,
  rowExtras,
  rowDetails,
  groupHeading,
}: {
  /** Accessible name for the `<table>` itself. */
  ariaLabel: string;
  columns: DirectoryColumn<Row>[];
  /** Already filtered/sorted/paginated by the caller — this component
   * renders exactly this array, nothing more. */
  rows: Row[];
  /** React list key for each row. */
  rowKey: (row: Row) => string;
  /** The table's current sort, or `null`/omitted for unsorted. Has no
   * effect unless `onSort` is also provided. */
  sort?: SortState | null;
  /** Called with a sortable column's `key` on that header's click; the caller re-sorts or refetches and passes
   * new `rows` and `sort` back. Omit to render every column as a plain, non-interactive `<th>`. */
  onSort?: (key: string) => void;
  /** Paired with `onLoadMore`, the same contract `LoadMoreButton` already
   * establishes elsewhere in the app. Omit both to render no pagination
   * control (e.g. an already-fully-loaded directory). */
  total?: number;
  onLoadMore?: () => void;
  /** Makes the first column's cell a `<button>` calling this with the clicked row. Mutually exclusive with
   * `rowHref`, which wins if both are passed. */
  onRowClick?: (row: Row) => void;
  /** Makes the first column's cell a `<Link>` to this href, for a bookmarkable, deep-linkable row. Takes priority
   * over `onRowClick`. */
  rowHref?: (row: Row) => string;
  /** For a row that cannot be opened although others can: the reason, shown as a tooltip on its name, which is drawn as
   * plain text instead of a link or button. Return `undefined` for a row that opens. */
  rowNotOpenableReason?: (row: Row) => string | undefined;
  /** Shown instead of the table when `rows` is empty. The caller decides
   * "nothing here yet" vs. "no results match this search/filter" copy —
   * only it knows whether a filter is currently active. */
  emptyState: ReactNode;
  /** Adds a Components column (where each row's record sits in the component tree) and an External references
   * column, each read for the whole page at once. A column appears only when a row has a value. `api` and
   * `referencesApi` are injectable for stories. */
  placements?: {
    projectId: string | undefined;
    /** The record type of the rows, or (a list of several types) a function giving each row's type. */
    artefactType: string | ((row: Row) => string);
    rowId: (row: Row) => string;
    /** Whether the row's record exists on the server; a row that is not stored yet (made in the browser) is not read for. */
    stored?: (row: Row) => boolean;
    api?: RecordPlacementsApi;
    referencesApi?: RecordReferencesApi;
    /** The sort keys of the Components and External references headers, when the list's server orders by them; the
     * headers are plain text without them. */
    sortKeys?: { places?: string; references?: string };
  };
  /** Adds a leading column of checkboxes for a bulk action; the caller owns the selected keys and the action itself. */
  selection?: DirectoryTableSelection<Row>;
  /** The record type's accent colour (`ENTITY_ACCENT_COLOR`), drawn as a stripe at the left edge of every row. */
  rowAccent?: string;
  /** Starts every cell at the top of its row (default: centred), where cells of a row differ in height by design. */
  alignTop?: boolean;
  /** A class and a `data-row-id` for a row, for a list that marks rows (a connection's two ends) and finds the row under
   * the pointer or the focus by `closest("[data-row-id]")`. */
  rowExtras?: (row: Row) => { className?: string; rowId?: string };
  /** A panel drawn in a row of its own under a record's row, for a record whose settings open in place. `render` returns the
   * panel, or `null` for a record whose panel is closed; the panel spans from the column `from` (a column key) to the last
   * column, so it starts level with that column's cells. Not used with `tier` columns. */
  rowDetails?: { from: string; render: (row: Row) => ReactNode };
  /** For a table whose rows fall into named groups (step types by category): the group a row belongs to. A heading row naming
   * the group is drawn before the first row of each run of one group, so the rows must already be in group order. Not used
   * with `tier` columns. */
  groupHeading?: (row: Row) => string;
  /** For a two-line table whose fields are short (a role picker, a status, a date): its lines stack as cards under 36rem of
   * its own room instead of 49rem, so a table in a panel beside a navigation menu keeps its columns. */
  compactLines?: boolean;
  /** For a table whose list has no Sort by field of its own: Sort by and Order fields shown only while the rows are
   * stacked as cards, over the same `sort`. */
  stackedSort?: {
    /** Called with the chosen sort, `null` for the list's own order. */
    onChange: (next: SortState | null) => void;
    /** What the list's own order is called ("Project order"). */
    defaultLabel: string;
    /** The help line describing that order. */
    defaultHelp: string;
    /** Every column the list can draw, so a column hidden by the chooser can still be sorted by; default `columns`. */
    columns?: DirectoryColumn<Row>[];
  };
}): JSX.Element {
  const strings = useStrings();
  const placed = usePagePlacementsByType(placements?.projectId, placementIdsByType(rows, placements), placements?.api);
  const showPlacements = placements !== undefined && rows.some((r) => (placed[placements.rowId(r)] ?? []).length > 0);
  const referenced = usePageReferencesByType(placements?.projectId, placementIdsByType(rows, placements), placements?.referencesApi);
  const showReferences = placements !== undefined && rows.some((r) => (referenced[placements.rowId(r)] ?? []).length > 0);
  const selectAll = useRef<HTMLInputElement>(null);
  const idPrefix = useId();
  const choosable = selection ? rows.filter((r) => selection.selectable?.(r) ?? true) : [];
  const chosen = selection ? choosable.filter((r) => selection.selected.has(rowKey(r))).length : 0;
  // `indeterminate` is a DOM property only, so it is set after render: some, but not all, of the choosable rows are selected.
  useEffect(() => {
    if (selectAll.current) selectAll.current.indeterminate = chosen > 0 && chosen < choosable.length;
  }, [chosen, choosable.length]);
  if (rows.length === 0) {
    return <>{emptyState}</>;
  }

  const { upper, lower, headerLower } = directoryLines(columns);
  const tiered = columns.some((c) => c.tier || c.under);
  const headSpan = headerLower.length > 0 ? 2 : undefined;
  const span = lower.length > 0 ? 2 : undefined;
  const headerId = (column: DirectoryColumn<Row>) => (tiered ? `${idPrefix}-${column.key}` : undefined);

  // The identifying columns, those ahead of the two lines, stand level with the middle of their record; a column that
  // follows them (row controls) stays on the upper line, beside the other controls.
  const firstTier = columns.findIndex((c) => c.tier);
  const isOuter = (column: DirectoryColumn<Row>) => tiered && !column.tier && (firstTier < 0 || columns.indexOf(column) < firstTier);

  const headerCell = (column: DirectoryColumn<Row>, spans: boolean) => {
    const rowSpan = spans ? headSpan : undefined;
    const shared = cellProps(column, isOuter(column));
    const help = column.help && typeof column.label === "string" ? <FieldHelp label={column.label} help={column.help} /> : null;
    const action = help ? <>{column.headerAction}{help}</> : column.headerAction;
    // A heading with no text (a column of row controls) is still named for a screen reader.
    const heading = column.label === "" ? <span className="sr-only">{strings.common.actionsColumn}</span> : column.label;
    if (column.sortable && onSort) {
      return (
        <SortableHeader
          key={column.key} id={headerId(column)} rowSpan={rowSpan} label={column.label} sortKey={column.key} sort={sort}
          onSort={onSort} action={action} namedByLabel={help !== null} {...shared}
        />
      );
    }
    const nameId = help ? `${idPrefix}-${column.key}-name` : undefined;
    return (
      <th
        key={column.key} id={headerId(column)} rowSpan={rowSpan} aria-labelledby={nameId} {...shared}
        style={{ ...shared.style, ...(column.width ? { width: column.width } : {}) }}
      >
        {action ? <span className="th-with-action"><span id={nameId}>{column.label}</span>{action}</span> : heading}
      </th>
    );
  };

  const bodyCell = (row: Row, { column, spans, index, under }: LineCell<Row>) => {
    const content = index === 0 ? renderFirstCell({ row, content: column.render(row), onRowClick, rowHref, notOpenableReason: rowNotOpenableReason?.(row) }) : column.render(row);
    const below = under?.render(row);
    return (
      <td
        key={column.key} {...cellProps(column, isOuter(column))} rowSpan={spans ? span : undefined}
        headers={headerId(column)}
        data-label={index > 0 && typeof column.label === "string" ? column.label : undefined}
      >
        {tiered ? <div className="directory-line-field">{content}</div> : content}
        {below ? <div className="directory-line-field">{below}</div> : null}
      </td>
    );
  };

  const rowPropsOf = (row: Row) => {
    const extras = rowExtras?.(row);
    return {
      className: [rowAccent ? "entity-accent-row" : undefined, extras?.className].filter(Boolean).join(" ") || undefined,
      style: rowAccent ? ({ ["--entity-accent-color" as string]: rowAccent } as CSSProperties) : undefined,
      "data-row-id": extras?.rowId,
    };
  };

  const leadingColumns = (selection ? 1 : 0) + Math.max(0, upper.findIndex((cell) => cell.column.key === rowDetails?.from));
  const columnCount = (selection ? 1 : 0) + upper.length + (showPlacements ? 1 : 0) + (showReferences ? 1 : 0);
  const detailsRow = (row: Row) => {
    const panel = rowDetails && !tiered ? rowDetails.render(row) : null;
    if (panel === null || panel === undefined) return null;
    return (
      <tr className="directory-table-details">
        {leadingColumns > 0 && <td colSpan={leadingColumns} aria-hidden="true" />}
        <td colSpan={columnCount - leadingColumns}>{panel}</td>
      </tr>
    );
  };

  const bodyRows = (row: Row) => (
    <>
      <tr {...rowPropsOf(row)}>
        {selection && (
          <td rowSpan={span}>
            {(selection.selectable?.(row) ?? true) && (
              <InlineCheckbox
                ariaLabel={selection.label(row)} checked={selection.selected.has(rowKey(row))}
                onChange={(checked) => {
                  const next = new Set(selection.selected);
                  if (checked) next.add(rowKey(row));
                  else next.delete(rowKey(row));
                  selection.onChange(next);
                }}
              />
            )}
          </td>
        )}
        {upper.map((cell) => bodyCell(row, cell))}
        {showPlacements && placements && (
          <td rowSpan={span}>{placementsText(placed[placements.rowId(row)])}</td>
        )}
        {showReferences && placements && (
          <td rowSpan={span}><ReferencesCell references={referenced[placements.rowId(row)]} /></td>
        )}
      </tr>
      {lower.length > 0 && <tr {...rowPropsOf(row)}>{lower.map((cell) => bodyCell(row, cell))}</tr>}
      {detailsRow(row)}
    </>
  );

  return (
    <div className={tiered ? `stack directory-lines-room${compactLines ? " directory-lines-room--compact" : ""}` : "stack"}>
      {stackedSort && onSort && (
        <StackedSort
          columns={stackedSort.columns ?? columns} explained={columns.filter((c) => !c.under)} sort={sort} onChange={stackedSort.onChange}
          defaultLabel={stackedSort.defaultLabel} defaultHelp={stackedSort.defaultHelp}
        />
      )}
      <div className={columns.some((c) => c.hideBelow && !c.tier) ? "directory-table-scroll--responsive" : undefined} style={{ overflowX: "auto" }}>
        <table aria-label={ariaLabel} className={[alignTop || tiered ? "directory-table--top" : "", tiered ? "directory-table--lines" : "", tiered && compactLines ? "directory-table--compact" : ""].filter(Boolean).join(" ") || undefined}>
          <thead>
            <tr>
              {selection && (
                <th style={{ width: "2rem" }} rowSpan={headSpan}>
                  <input
                    ref={selectAll} type="checkbox" aria-label={selection.allLabel ?? "Select all rows"}
                    checked={choosable.length > 0 && chosen === choosable.length} disabled={choosable.length === 0}
                    onChange={(e) => {
                      const next = new Set(selection.selected);
                      choosable.forEach((r) => (e.target.checked ? next.add(rowKey(r)) : next.delete(rowKey(r))));
                      selection.onChange(next);
                    }}
                  />
                </th>
              )}
              {upper.map((cell) => headerCell(cell.column, cell.spans))}
              {showPlacements && (placements?.sortKeys?.places && onSort
                ? <SortableHeader rowSpan={headSpan} label={strings.placements.label} sortKey={placements.sortKeys.places} sort={sort} onSort={onSort} />
                : <th rowSpan={headSpan}>{strings.placements.label}</th>)}
              {showReferences && (placements?.sortKeys?.references && onSort
                ? <SortableHeader rowSpan={headSpan} label={strings.references.column} sortKey={placements.sortKeys.references} sort={sort} onSort={onSort} />
                : <th rowSpan={headSpan}>{strings.references.column}</th>)}
            </tr>
            {headerLower.length > 0 && <tr>{headerLower.map((column) => headerCell(column, false))}</tr>}
          </thead>
          {tiered ? (
            rows.map((row) => <tbody key={rowKey(row)}>{bodyRows(row)}</tbody>)
          ) : (
            <tbody>
              {rows.map((row, index) => {
                const group = groupHeading?.(row);
                const heading = group !== undefined && (index === 0 || groupHeading?.(rows[index - 1]) !== group) ? group : null;
                return (
                  <Fragment key={rowKey(row)}>
                    {heading !== null && <tr className="directory-table-group"><th scope="colgroup" colSpan={columnCount}>{heading}</th></tr>}
                    {bodyRows(row)}
                  </Fragment>
                );
              })}
            </tbody>
          )}
        </table>
      </div>
      {total !== undefined && onLoadMore && <LoadMoreButton loaded={rows.length} total={total} onClick={onLoadMore} />}
    </div>
  );
}

/** The first column's cell content, optionally wrapped in a `<Link>` or `<button>` (`rowHref` wins). Both use the
 * same `.directory-table-row-trigger` styling, so a navigating row and a panel-opening row look identical; a row with a
 * not-openable reason is plain text with the reason as a tooltip. */
function renderFirstCell<Row>({
  row,
  content,
  onRowClick,
  rowHref,
  notOpenableReason,
}: {
  row: Row;
  content: ReactNode;
  onRowClick: ((row: Row) => void) | undefined;
  rowHref: ((row: Row) => string) | undefined;
  notOpenableReason: string | undefined;
}): ReactNode {
  if (notOpenableReason && (rowHref || onRowClick)) {
    return (
      <Tooltip label={notOpenableReason} wrap style={{ display: "block", minWidth: 0 }}>
        <span className="directory-table-row-static" tabIndex={0}>{content}</span>
      </Tooltip>
    );
  }
  if (rowHref) {
    return (
      <Link to={rowHref(row)} className="directory-table-row-trigger">
        {content}
      </Link>
    );
  }
  if (onRowClick) {
    return (
      <button type="button" className="directory-table-row-trigger" onClick={() => onRowClick(row)}>
        {content}
      </button>
    );
  }
  return content;
}
