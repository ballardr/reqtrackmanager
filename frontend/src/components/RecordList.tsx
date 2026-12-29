/**
 * Module: components/RecordList
 *
 * A list of records a person can read as a table or as tiles: the view toggle above the list, and the same rows, columns,
 * sort, selection and empty state in either view (docs/ux-style-guide.md, "Pattern: tile view of a record list").
 *
 * Design decisions: the page keeps the chosen view (`useViewMode`, remembered per page and person) and passes it here,
 * since other controls of a page may depend on it. The table is the default. Every view of the rows is one button of the
 * one toggle: a list with a bulk edit grid, a tree or a matrix passes it here and never chooses it with tabs.
 *
 * The table stands on the page, never in a card of its own (docs/ux-style-guide.md, "Pattern: table ground").
 *
 * External dependencies: `DirectoryTable`, `RecordTileView`, `ViewToggle`.
 */
import type { ReactNode } from "react";

import { DirectoryTable, type DirectoryTableProps } from "./DirectoryTable";
import { RecordTileView, type RecordTile } from "./RecordTileView";
import { ViewToggle, type ViewMode } from "./ViewToggle";

/**
 * @param props The `DirectoryTable` properties of the list, and:
 * @param props.view The page's view choice, as `useViewMode(pageKey, "list")` returns it.
 * @param props.tile What a tile needs beyond the columns: the record's name, and any extra marks, picture or controls.
 * @param props.toolbar Controls at the left of the toggle's row (a selection bar).
 * @param props.tools Controls beside the toggle (a grid's Save).
 * @param props.grid The bulk edit grid, for a person who may edit the rows; the toggle offers it only when given.
 * @param props.tree The same rows as a tree; the toggle offers it only when given.
 * @param props.matrix The same rows plotted on two axes; the toggle offers it only when given.
 */
export function RecordList<Row>({ view, tile, toolbar, tools, grid, tree, matrix, ...table }: DirectoryTableProps<Row> & {
  view: readonly [ViewMode, (mode: ViewMode) => void];
  tile: RecordTile<Row>;
  toolbar?: ReactNode;
  tools?: ReactNode;
  grid?: ReactNode;
  tree?: ReactNode;
  matrix?: ReactNode;
}) {
  const [stored, setMode] = view;
  const drawn: Partial<Record<ViewMode, ReactNode>> = { grid, tree, matrix };
  const mode = stored === "tiles" || drawn[stored] ? stored : "list";
  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
        <div>{toolbar}</div>
        <div className="row" style={{ alignItems: "center" }}>
          {tools}
          <ViewToggle mode={mode} onChange={setMode} showTreeOption={Boolean(tree)} showMatrixOption={Boolean(matrix)} showGridOption={Boolean(grid)} />
        </div>
      </div>
      {mode === "tiles" ? <RecordTileView {...table} tile={tile} /> : mode === "list" ? <DirectoryTable {...table} /> : drawn[mode]}
    </div>
  );
}
