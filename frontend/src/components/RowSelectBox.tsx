/**
 * Module: components/RowSelectBox
 *
 * The selection boxes of a list with a bulk action: the box that selects every record, and the box of one record, the same in a table row (`DirectoryTable`) and on a tile
 * (`RecordTileView`), with the selection contract both take.
 *
 * Design decisions: the caller owns the set of selected keys; a record that cannot be selected shows a disabled box with
 * the reason when the list gives one, so its absence from the selection is explained, and nothing otherwise.
 * External dependencies: `InlineCheckbox`, `Tooltip`.
 */
import { useEffect, useRef } from "react";

import { InlineCheckbox } from "./FormFields";
import { Tooltip } from "./Tooltip";
import { t } from "../i18n/strings";

/** Row selection for a bulk action: a leading column of checkboxes, with a box in the header that selects every row that can be. */
export interface DirectoryTableSelection<Row> {
  /** The keys (`rowKey`) of the selected rows. The caller owns the set. */
  selected: ReadonlySet<string>;
  /** Called with the new set when a box is ticked or cleared. */
  onChange: (next: Set<string>) => void;
  /** The box's accessible name for a row ("Select ELM-001"). */
  label: (row: Row) => string;
  /** Whether a row can be selected (another owner's record cannot); omit when every row can be. */
  selectable?: (row: Row) => boolean;
  /** Why a row that cannot be selected cannot: its box is drawn disabled with this as its tooltip. Without it the row
   * shows no box. */
  notSelectableReason?: string;
  /** The header box's accessible name (default "Select all rows"). */
  allLabel?: string;
}

/**
 * @param selection The list's selection.
 * @param row The record.
 * @param rowKey The record's key in the selection.
 * @returns The box, a disabled box with its reason, or nothing for a record that cannot be selected and has no reason.
 */
export function RowSelectBox<Row>({ selection, row, rowKey }: { selection: DirectoryTableSelection<Row>; row: Row; rowKey: string }) {
  if (!(selection.selectable?.(row) ?? true)) {
    if (!selection.notSelectableReason) return null;
    return (
      <Tooltip label={selection.notSelectableReason} wrap>
        <span tabIndex={0}><InlineCheckbox ariaLabel={selection.label(row)} checked={false} disabled onChange={() => undefined} /></span>
      </Tooltip>
    );
  }
  return (
    <InlineCheckbox
      ariaLabel={selection.label(row)} checked={selection.selected.has(rowKey)}
      onChange={(checked) => {
        const next = new Set(selection.selected);
        if (checked) next.add(rowKey);
        else next.delete(rowKey);
        selection.onChange(next);
      }}
    />
  );
}

/**
 * @param selection The list's selection.
 * @param rows The rows shown.
 * @param rowKey The key of a row in the selection.
 * @returns A box that selects or clears every shown row that can be selected; partly set when only some are.
 */
export function SelectAllBox<Row>({ selection, rows, rowKey }: { selection: DirectoryTableSelection<Row>; rows: Row[]; rowKey: (row: Row) => string }) {
  const box = useRef<HTMLInputElement>(null);
  const choosable = rows.filter((r) => selection.selectable?.(r) ?? true);
  const chosen = choosable.filter((r) => selection.selected.has(rowKey(r))).length;
  // `indeterminate` is a DOM property only, so it is set after render.
  useEffect(() => {
    if (box.current) box.current.indeterminate = chosen > 0 && chosen < choosable.length;
  }, [chosen, choosable.length]);
  return (
    <input
      ref={box} type="checkbox" aria-label={selection.allLabel ?? t().common.selectAllRows}
      checked={choosable.length > 0 && chosen === choosable.length} disabled={choosable.length === 0}
      onChange={(e) => {
        const next = new Set(selection.selected);
        choosable.forEach((r) => (e.target.checked ? next.add(rowKey(r)) : next.delete(rowKey(r))));
        selection.onChange(next);
      }}
    />
  );
}
