/**
 * Module: modules/traceability/PolicyTable
 *
 * The one table every Governance policy screen draws: a row per record type (a lifecycle, an approval gate, a review
 * schedule) with the policy's own columns after the type's name and one row menu at the end, so a profile's tab and a
 * project's section read the same.
 *
 * Responsibilities:
 * - Order the rows with a header click, the sort kept in the address (`useUrlSort`), every data column sortable.
 * - Offer the row menu only when the row has an action (a person who cannot manage sees a read-only table).
 * - Show `emptyText` when no record type of the organisation has such a policy.
 * - Offer the column chooser (`useOptionalColumns`) when the caller marks columns `optional` and names the table
 *   (`chooserKey`), so a table of five or more data columns lets a person hide the ones they do not need.
 *
 * - Mark a type added here that has no rule yet "Not saved": such a row is not kept until a rule is set.
 * - Show the general row (`ALL_TYPES`) first, and of the other rows only those the caller says have a rule of their
 *   own (`given`), with a control to add one (`AddRecordType`).
 *
 * Design decisions: the table is a `DirectoryTable`; the caller supplies each column's cell and its sort value, so a
 * cell and its order always agree. A row's one action ("Edit ...") opens the caller's dialog; the table owns no edit state.
 */
import type { ReactNode } from "react";

import { ActionMenu, type ActionMenuItem } from "./ActionMenu";
import { AddRecordType } from "./AddRecordType";
import { CellText } from "./CellText";
import { HeadingToolbar } from "./headingActions";
import { UnsavedBadge } from "./UnsavedBadge";
import { DirectoryTable, type DirectoryColumn } from "./DirectoryTable";
import { cycleSort, type SortState } from "./sortState";
import { useAddedTypes } from "../hooks/useAddedTypes";
import { useOptionalColumns } from "../hooks/useOptionalColumns";
import { useUrlSort } from "../hooks/useUrlFilter";
import { sortRows, type SortValue } from "../utils/sortRows";
import { useStrings } from "../context/TerminologyContext";

/** The `artefact_type` of the general row, which every type without a row of its own takes. */
export const ALL_TYPES = "*";

/** A column after the type's name. A row limited to one type of record (`subtype`) is listed after its record type's own row. */
export interface PolicyColumn<Row> {
  key: string;
  label: string;
  render: (row: Row) => ReactNode;
  /** The value the column is ordered by; it matches what the cell shows. */
  sortValue: (row: Row) => SortValue;
  /** What the column's values mean, one line per option: a `(?)` beside the heading. */
  help?: string;
  /** A CSS width for a column of short values (a number of days). */
  width?: string;
  /** A width the column always has, so the same column of two tables stacked on a page lines up (`"16rem"`). */
  fixedWidth?: string;
  /** The person can hide the column; it is listed in the column chooser. */
  optional?: boolean;
  /** An optional column that is off until the person chooses it. */
  defaultHidden?: boolean;
}

/** The row every policy table holds: a registered record type, or one type of its records (`subtype`) a policy is limited to. */
export interface PolicyRow {
  artefact_type: string;
  label: string;
  subtype?: string | null;
}

/**
 * @param ariaLabel The table's accessible name ("Approval policy by record type").
 * @param rows One row per record type, in the order the API returned them.
 * @param columns The policy's own columns, after the type's name.
 * @param rowMenu The row's menu items (`Edit approvers`), or `null` for a row with none; the whole menu is left out when no row has one.
 * @param rowMenuLabel The row menu's accessible name, which names the row (`Actions for Decision`).
 * @param emptyText The empty state, shown when there are no rows.
 * @param chooserKey Names the table for the column chooser, which remembers each person's choice; required when a column is `optional`.
 * @param given Whether a type's row has a rule of its own. When passed, only such rows, the general row, rows limited to
 *   a sub-type and rows added here are shown.
 * @param onAdd Called with a row just added, to open its editor.
 * @param menu The table's own menu (`ListMenuItems`), drawn with its other controls in the heading row.
 * @param onDiscard Called with a row that was added, has no stored rule and is removed, to forget its unsaved edits.
 */
export function PolicyTable<Row extends PolicyRow>({
  ariaLabel, rows, columns, rowMenu, rowMenuLabel, emptyText, chooserKey, given, onAdd, onDiscard, menu,
}: {
  ariaLabel: string;
  rows: Row[];
  columns: PolicyColumn<Row>[];
  rowMenu?: (row: Row) => ActionMenuItem[] | null;
  rowMenuLabel?: (row: Row) => string;
  emptyText: string;
  chooserKey?: string;
  given?: (row: Row) => boolean;
  onAdd?: (row: Row) => void;
  onDiscard?: (row: Row) => void;
  menu?: ReactNode;
}) {
  const strings = useStrings();
  const keys = ["type", ...columns.map((c) => c.key)] as const;
  const [sort, setSort] = useUrlSort(keys);
  const values: Record<string, (row: Row) => SortValue> = { type: (row) => row.label };
  for (const column of columns) values[column.key] = column.sortValue;
  const ruled = new Set(given ? rows.filter((row) => row.artefact_type !== ALL_TYPES && given(row)).map((row) => row.artefact_type) : []);
  const { added, add: addType, discard, removing, pending } = useAddedTypes(ruled);
  const own = (row: Row) => row.artefact_type === ALL_TYPES || !!row.subtype || (given?.(row) ?? true) || added.has(row.artefact_type);
  const listed = given ? rows.filter(own) : rows;
  const ordered = sortRows(listed, sort, values);
  const sorted = [...ordered.filter((row) => row.artefact_type === ALL_TYPES), ...ordered.filter((row) => row.artefact_type !== ALL_TYPES)];
  const addable = given ? rows.filter((row) => !own(row)) : [];
  const add = addable.length > 0 ? (
    <AddRecordType
      options={addable.map((row) => ({ value: row.artefact_type, label: row.label }))}
      onAdd={(type) => {
        addType(type);
        const row = addable.find((candidate) => candidate.artefact_type === type);
        if (row) onAdd?.(row);
      }}
    />
  ) : null;
  const general = rows.some((row) => row.artefact_type === ALL_TYPES);
  const discardable = (row: Row) => given !== undefined && pending(row.artefact_type);
  const itemsOf = (row: Row): ActionMenuItem[] => [
    ...(rowMenu?.(row) ?? [])
      .filter((item) => !(discardable(row) && item.label === strings.policyTable.remove))
      .map((item) => (item.danger ? { ...item, onSelect: () => { removing(row.artefact_type); item.onSelect(); } } : item)),
    ...(discardable(row) ? [{
      label: strings.policyTable.remove, danger: true,
      onSelect: () => { discard(row.artefact_type); onDiscard?.(row); },
    }] : []),
  ];
  const hasMenu = rows.some((row) => itemsOf(row).length > 0);

  const tableColumns: DirectoryColumn<Row>[] = [
    {
      key: "type", label: "Record type", sortable: true, minWidth: "10rem",
      help: general ? strings.help.policyGeneralRow : undefined,
      render: (row) => discardable(row) ? (
        <div className="stack" style={{ gap: "var(--space-1)", minWidth: 0, alignItems: "flex-start" }}>
          <CellText lines={2}>{row.label}</CellText>
          <UnsavedBadge />
        </div>
      ) : row.subtype ? (
        <div className="stack" style={{ gap: "var(--space-1)", paddingLeft: "var(--space-4)", minWidth: 0 }}>
          <CellText lines={2}>{row.label}</CellText>
          <CellText lines={2} className="text-muted">{`Limited to ${row.subtype}`}</CellText>
        </div>
      ) : <CellText lines={2}>{row.label}</CellText>,
    },
    ...columns.map((column): DirectoryColumn<Row> => ({
      key: column.key, label: column.label, help: column.help, sortable: true, width: column.width, fixedWidth: column.fixedWidth, render: column.render,
      optional: column.optional, defaultHidden: column.defaultHidden,
    })),
  ];
  if (hasMenu) {
    tableColumns.push({
      key: "actions",
      label: <span className="sr-only">Actions</span>,
      width: "3rem",
      render: (row) => {
        const items = itemsOf(row);
        return items.length > 0 ? <ActionMenu triggerLabel={rowMenuLabel?.(row) ?? `Actions for ${row.label}`} items={items} /> : null;
      },
    });
  }

  const body = { ariaLabel, rows: sorted, sort, onSort: (key: string) => setSort((current) => cycleSort(current, key as (typeof keys)[number])), emptyText, add, menu };
  return chooserKey
    ? <ChosenColumnsTable {...body} chooserKey={chooserKey} columns={tableColumns} />
    : <TableBody {...body} columns={tableColumns} chooser={null} />;
}

/** The table with the column chooser bound to its optional columns (`useOptionalColumns` needs the person's preferences). */
function ChosenColumnsTable<Row extends PolicyRow>({ chooserKey, columns, ...body }: Omit<BodyProps<Row>, "chooser"> & { chooserKey: string }) {
  const shown = useOptionalColumns(chooserKey, columns, { empty: body.rows.length === 0 });
  return <TableBody {...body} columns={shown.columns} chooser={shown.chooser} />;
}

interface BodyProps<Row> {
  ariaLabel: string;
  rows: Row[];
  columns: DirectoryColumn<Row>[];
  sort: SortState | null;
  onSort: (key: string) => void;
  emptyText: string;
  chooser: ReactNode;
  add: ReactNode;
  menu: ReactNode;
}

/** The table, with its controls in the heading row of the group it belongs to. */
function TableBody<Row extends PolicyRow>({ ariaLabel, rows, columns, sort, onSort, emptyText, chooser, add, menu }: BodyProps<Row>) {
  return (
    <div className="stack">
      <HeadingToolbar>{add}{menu}{chooser}</HeadingToolbar>
      {/* filter-not-needed: one row for each record type of the installed modules */}
      <DirectoryTable
        ariaLabel={ariaLabel}
        columns={columns}
        rows={rows}
        rowKey={(row) => `${row.artefact_type}/${row.subtype ?? ""}`}
        alignTop
        sort={sort}
        onSort={onSort}
        emptyState={<p className="text-muted">{emptyText}</p>}
        />
    </div>
  );
}
