/**
 * Module: components/RecordTileView
 *
 * The tile view of a list of records, drawn from the columns the list gives `DirectoryTable`, so a tile and a table row
 * show the same values and a column hidden in the column chooser leaves both.
 *
 * Responsibilities: one `TileCard` per row with the code above the title, the status under it and every other shown
 * column as a label and its value; the list's row menu, selection boxes, components, external references and "Show more".
 *
 * Design decisions:
 * - Every shown column is drawn, never a fixed number of them: the column chooser decides, so no choice is ignored.
 * - The status sits in a wrapping row under the title, since a badge keeps its width and beside a title would leave a
 *   narrow card no room for the name.
 * - The title is a string the list gives (`tile.name`): it is cut with an ellipsis and repeated in a tooltip. What the
 *   Name column shows beside the name (a "From project" label, a badge) is `tile.extra`.
 * - Core component: it names no record type. A picture is a slot the list fills (`tile.picture`).
 *
 * External dependencies: `TileCard`, `RowSelectBox`, `usePagePlacements`, `usePageReferences`.
 */
import type { ReactNode } from "react";

import { placementsText } from "../api/placements";
import { useStrings } from "../context/TerminologyContext";
import { usePagePlacementsByType } from "../hooks/usePagePlacements";
import { usePageReferencesByType } from "../hooks/usePageReferences";

import { BadgeList } from "./BadgeList";
import { CODE_COLUMN_KEYS, CONTROL_COLUMN_KEYS, NAME_COLUMN_KEYS } from "./columnKeys";
import type { DirectoryColumn, DirectoryTableProps } from "./DirectoryTable";
import { placementIdsByType } from "./placementIds";
import { LoadMoreButton } from "./LoadMoreButton";
import { ReferencesCell } from "./ReferencesCell";
import { RowSelectBox, SelectAllBox } from "./RowSelectBox";
import { TileCard, TileGrid } from "./TileCard";

/** What a tile needs of a list beyond its columns. */
export interface RecordTile<Row> {
  /** The record's name as plain text. */
  name: (row: Row) => string;
  /** What the list shows beside the name: a "From project" label, a mark. */
  extra?: (row: Row) => ReactNode;
  /** A small picture drawn beside the values (a file's preview). */
  picture?: (row: Row) => ReactNode;
  /** Controls at the right of the title, when the list has no `actions` column. */
  actions?: (row: Row) => ReactNode;
  /** A part of the record that opens in place, drawn under the values across the whole tile. */
  details?: (row: Row) => ReactNode;
  /** The address of a file the title opens in a new tab, for a row that is a file and not a record. */
  fileHref?: (row: Row) => string;
}

/** A column's name beside its value on a tile. */
function columnName<Row>(column: DirectoryColumn<Row>): ReactNode {
  return typeof column.label === "string" ? column.label : (column.chooserLabel ?? column.label);
}

/**
 * @param props The list's `DirectoryTable` properties (the ones about a table's own shape have no effect here) and `tile`.
 * @returns The tiles, or the list's empty state.
 */
export function RecordTileView<Row>({
  ariaLabel, columns, rows, rowKey, total, onLoadMore, onRowClick, rowHref, rowNotOpenableReason, emptyState, placements,
  selection, rowAccent, tile,
}: DirectoryTableProps<Row> & { tile: RecordTile<Row> }) {
  const strings = useStrings();
  const ids = placementIdsByType(rows, placements);
  const placed = usePagePlacementsByType(placements?.showComponents === false ? undefined : placements?.projectId, ids, placements?.api);
  const referenced = usePageReferencesByType(placements?.projectId, ids, placements?.referencesApi);
  if (rows.length === 0) return <>{emptyState}</>;

  const code = columns.find((c) => CODE_COLUMN_KEYS.has(c.key));
  const status = columns.find((c) => c.key === "status");
  const actions = columns.find((c) => c.key === "actions");
  const values = columns.filter((c) => c !== code && c !== status && !CONTROL_COLUMN_KEYS.has(c.key) && !NAME_COLUMN_KEYS.has(c.key));

  return (
    <div className="stack">
      {selection && (
        <div className="row record-tiles-select-all">
          <SelectAllBox selection={selection} rows={rows} rowKey={rowKey} />
          <span aria-hidden="true">{selection.allLabel ?? strings.common.selectAllRows}</span>
        </div>
      )}
      <TileGrid label={ariaLabel}>
        {rows.map((row) => {
          const key = rowKey(row);
          const notOpenable = rowNotOpenableReason?.(row);
          const places = placementsText(placed[key]);
          const references = referenced[key] ?? [];
          const picture = tile.picture?.(row);
          return (
            <TileCard
              key={key} title={tile.name(row)} accentColor={rowAccent}
              to={notOpenable ? undefined : rowHref?.(row)}
              onOpen={!notOpenable && !rowHref && onRowClick ? () => onRowClick(row) : undefined}
              fileHref={tile.fileHref?.(row)} notOpenableReason={notOpenable}
              actions={actions ? actions.render(row) : tile.actions?.(row)}
              eyebrow={(code || selection) && (
                <div className="row record-tile-eyebrow">
                  {selection && <RowSelectBox selection={selection} row={row} rowKey={key} />}
                  {code && <span className="text-muted directory-table-code">{code.render(row)}</span>}
                </div>
              )}
            >
              {tile.extra && <div className="record-tile-extra">{tile.extra(row)}</div>}
              {status && <BadgeList>{status.render(row)}</BadgeList>}
              <div className="record-tile-body">
                {picture && <div className="record-tile-picture">{picture}</div>}
                <dl className="record-tile-values">
                  {values.map((column) => (
                    <div key={column.key}><dt>{columnName(column)}</dt><dd>{column.render(row)}</dd></div>
                  ))}
                  {places && <div><dt>{strings.placements.label}</dt><dd>{places}</dd></div>}
                  {references.length > 0 && <div><dt>{strings.references.column}</dt><dd><ReferencesCell references={references} /></dd></div>}
                </dl>
              </div>
              {tile.details?.(row)}
            </TileCard>
          );
        })}
      </TileGrid>
      {total !== undefined && onLoadMore && <LoadMoreButton loaded={rows.length} total={total} onClick={onLoadMore} />}
    </div>
  );
}
