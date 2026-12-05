/**
 * Module: components/deliveryColumns
 *
 * The column settings the two delivery status tables (`StagePlanTable`, `ComponentTracksList`) share: the width of the
 * status column, a controls column and where each field sits in the two-line rows of the Project status page, so both
 * tables line up the same way.
 *
 * Dependencies: `DirectoryTable`'s `fixedWidth`; the cells themselves are in `DeliveryCells`.
 */
import type { ReactNode } from "react";

import type { DirectoryColumn } from "./DirectoryTable";

/** The width of the status column in both tables, wide enough for a typical status name beside the chevron. */
export const DELIVERY_STATUS_WIDTH = "12rem";

/** The width of the actions column. */
const ACTIONS_WIDTH = "4rem";

/** Where each field sits in a two-line delivery row, by column key; the other columns (component, stage) span both lines,
 * and the notes (`state`) are drawn under the first of them, with no heading. */
const DELIVERY_TIERS: Record<string, NonNullable<DirectoryColumn<unknown>["tier"]>> = {
  progress: { slot: 0, line: "upper" }, owner: { slot: 0, line: "lower" },
  phase: { slot: 1, line: "upper" },
  current: { slot: 2, line: "upper" }, expected: { slot: 2, line: "lower" },
};

/** The reading order of the fields: the upper line, then the lower. The column chooser lists them in this order. */
const DELIVERY_ORDER = ["progress", "phase", "current", "owner", "expected"];

/**
 * A delivery table's columns as two-line rows.
 *
 * @param columns The flat columns, the first the row's name, keyed `progress`, `phase`, `current`, `owner` and `expected`
 *   for the fields that move to the two lines, `state` for the notes drawn under the name (neither headed nor sorted there) and `actions` for a controls
 *   column, which stays last; any other column stays outer.
 * @returns The name, its notes, the other outer columns, the fields in reading order, each with its place, then the controls.
 */
export function deliveryLines<Row>(columns: DirectoryColumn<Row>[]): DirectoryColumn<Row>[] {
  const [name, ...outer] = columns.filter((c) => !(c.key in DELIVERY_TIERS) && c.key !== "state" && c.key !== "actions");
  const notes = columns.filter((c) => c.key === "state").map((c) => ({ ...c, under: name.key, sortable: false }));
  const fields = DELIVERY_ORDER.flatMap((key) => columns.filter((c) => c.key === key).map((c) => ({ ...c, tier: DELIVERY_TIERS[key] })));
  return [name, ...notes, ...outer, ...fields, ...columns.filter((c) => c.key === "actions")];
}

/**
 * The last column of a delivery table that holds a row's own control: always drawn, never chosen away, one width on every
 * row.
 *
 * @param label The column's name for assistive technology (the header shows no text).
 * @param render The row's control; `null` for a row with none.
 */
export function deliveryActionsColumn<Row>(label: string, render: (row: Row) => ReactNode): DirectoryColumn<Row> {
  return {
    key: "actions", label: <span className="sr-only">{label}</span>, fixedWidth: ACTIONS_WIDTH,
    render: (row) => {
      const content = render(row);
      return content === null ? null : <span style={{ display: "flex", gap: "var(--space-2)", flexWrap: "nowrap" }}>{content}</span>;
    },
  };
}
