/**
 * Module: components/deliveryColumns
 *
 * The column settings the two delivery status tables (`StagePlanTable`, `ComponentTracksList`) share: the width of the
 * status column and the last column that holds a row's controls, so both tables line up the same way.
 *
 * Dependencies: `DirectoryTable`'s `fixedWidth`; the cells themselves are in `DeliveryCells`.
 */
import type { ReactNode } from "react";

import type { DirectoryColumn } from "./DirectoryTable";

/** The width of the status column in both tables, wide enough for a typical status name beside the chevron. */
export const DELIVERY_STATUS_WIDTH = "14rem";

/** The width of the actions column for one control, and for two. */
const ACTIONS_WIDTH = { one: "4rem", two: "7rem" } as const;

/**
 * The last column of a delivery table: the controls of a row, always drawn, never chosen away, one width on every row.
 *
 * @param label The column's name for assistive technology (the header shows no text).
 * @param controls How many controls a row can hold at most (1 or 2), which sets the width.
 * @param render The row's controls; `null` for a row with none (for example a track that does not apply).
 */
export function deliveryActionsColumn<Row>(label: string, controls: 1 | 2, render: (row: Row) => ReactNode): DirectoryColumn<Row> {
  return {
    key: "actions", label: <span className="sr-only">{label}</span>,
    fixedWidth: controls === 2 ? ACTIONS_WIDTH.two : ACTIONS_WIDTH.one,
    render: (row) => {
      const content = render(row);
      return content === null ? null : <span style={{ display: "flex", gap: "var(--space-2)", flexWrap: "nowrap" }}>{content}</span>;
    },
  };
}
