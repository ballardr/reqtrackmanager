/**
 * Module: hooks/useOptionalColumns
 *
 * The one step that gives a `DirectoryTable` list a column chooser. A list marks its columns `optional` (and
 * `defaultHidden` for one that is off until chosen) and passes the full column set here; the hook returns the columns
 * to draw and the shared `ColumnChooser` bound to them, remembered per person (`useColumnChoice`, `ui_preferences`).
 * A column that is not optional (the Name, the Code, the Status) is always drawn.
 *
 * The chooser changes the screen only: the list keeps the full column set for its Sort by field, Export and Import,
 * so a hidden column can still be sorted by and is still in a file.
 *
 * A list of records passes `records`, and the hook adds the columns modules contribute to those records
 * (`useContributedColumns`): they follow the list's own data columns, ahead of any row-controls column, and are chosen
 * in the same chooser.
 *
 * A list that holds nothing offers no chooser: there is nothing to show a column of. A list narrowed by a search or a filter
 * to no match keeps it, because the column the person needs may be the one they hid. The caller says which of the two an
 * empty table is (`empty`), a required argument so that a new list decides; `usePageListEmpty` answers it for a list page
 * whose filters are in the address.
 *
 * Dependencies: `ColumnChooser`, `useColumnChoice`, `useContributedColumns`, `DirectoryTable` (the column type).
 */
import type { ReactNode } from "react";

import { ColumnChooser } from "../components/ColumnChooser";
import type { DirectoryColumn } from "../components/DirectoryTable";
import { useColumnChoice } from "./useColumnChoice";
import { useContributedColumns, type ListRecords } from "./useContributedColumns";

/** The row controls that follow the data; a module's column is drawn before the first of them. */
const TRAILING_CONTROL_COLUMNS: ReadonlySet<string> = new Set(["actions", "preview", "order"]);
/** Columns that hold row controls, not data: they are never listed as a shown column. */
const CONTROL_COLUMNS: ReadonlySet<string> = new Set([...TRAILING_CONTROL_COLUMNS, "select", "reorder"]);

/** A column's name for the chooser: its `chooserLabel`, its text label, or its key. */
function chooserName<Row>(column: DirectoryColumn<Row>): string {
  return column.chooserLabel ?? (typeof column.label === "string" ? column.label : column.key);
}

/**
 * @param key Names the list; each list remembers its own choice (`column_choice_<key>`).
 * @param columns Every column the list can draw, in order. Mark the ones a person may hide `optional`.
 * @param options What the hook knows of the list beside its columns.
 * @param options.empty Whether the list holds nothing at all: loaded, no rows, and no search or filter in use.
 * @param options.records The list's records, to add the columns modules contribute; omit for a list that holds none.
 * @param options.size `sm` when the chooser sits beside small buttons (a settings group's actions).
 * @returns `columns`, the ones to draw now, and `chooser`, the control to place in the list's actions (null when the
 *   list holds nothing, or offers nothing to choose: fewer than two optional columns and none hidden by default).
 *   `componentsShown` is whether the table draws its Components column (`records.componentsOptional`).
 */
export function useOptionalColumns<Row>(
  key: string,
  columns: DirectoryColumn<Row>[],
  { empty, records, size }: { empty: boolean; records?: ListRecords<Row>; size?: "sm" },
): { columns: DirectoryColumn<Row>[]; chooser: ReactNode; componentsShown: boolean } {
  const optional = columns.filter((c) => c.optional);
  const idsKey = optional.map((c) => c.key).join("\n");
  const defaultsKey = optional.filter((c) => !c.defaultHidden).map((c) => c.key).join("\n");
  // Derived from the joined strings so the arrays keep their identity while the column set is unchanged.
  const allIds = idsKey ? idsKey.split("\n") : [];
  const defaultIds = defaultsKey ? defaultsKey.split("\n") : [];
  const choice = useColumnChoice(key, allIds, defaultIds);

  const contributed = useContributedColumns(key, records);

  const own = columns.filter((c) => !c.optional || choice.visible.includes(c.key));
  const controls = own.findIndex((c) => TRAILING_CONTROL_COLUMNS.has(c.key));
  const at = controls === -1 ? own.length : controls;
  const drawn = [...own.slice(0, at), ...contributed.columns, ...own.slice(at)];
  // A column that is off by default needs the chooser to be reachable, even when it is the list's only optional one.
  const offered = optional.length >= 2 || optional.some((c) => c.defaultHidden) || contributed.all.length > 0;
  const chooser = offered && !empty ? (
    <ColumnChooser
      columns={[...optional.map((c) => ({ id: c.key, label: chooserName(c) })), ...contributed.all.map(({ id, label }) => ({ id, label }))]}
      visible={[...choice.visible, ...contributed.visible]}
      onToggle={(id, shown) => (allIds.includes(id) ? choice.toggle(id, shown) : contributed.toggle(id, shown))}
      onReset={() => { choice.reset(); contributed.reset(); }}
      isDefault={choice.isDefault && contributed.isDefault}
      size={size}
      alwaysOn={columns.filter((c) => !c.optional && !CONTROL_COLUMNS.has(c.key)).map(chooserName)}
    />
  ) : null;
  return { columns: drawn, chooser, componentsShown: contributed.componentsShown };
}
