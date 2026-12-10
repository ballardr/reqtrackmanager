/**
 * Module: components/TreeRow
 *
 * The one row of a tree drawn inside a table cell or a list item: the guide lines of its depth, the shared plain
 * `TreeToggle` (or the gap a leaf keeps), then the row's own content. The steps outline and the pools and lanes of a
 * workflow draw their parent and child rows through it.
 *
 * Responsibilities:
 * - Indent the row by one step of `--tree-indent` per level and draw a line per level: the line of a parent runs from
 *   its chevron down to the elbow of its last child, and every child has a short branch to its own chevron or name.
 * - Own the fold control: a plain chevron with the accessible name of `TreeToggle`, or a caller's own name.
 * - `TreeRowDetails` carries the same lines past a panel placed under a row, so a line is never broken by it.
 *
 * Design decisions:
 * - Presentational: the caller owns which rows are shown and folded, and passes `treeGuides` for the visible rows.
 * - A line is drawn from the layout, not from measured offsets: its horizontal place is the centre of the chevron's
 *   column (an absolutely positioned line keeps its place in the flow), its vertical extent is the host's own box, and
 *   the elbow is level with the chevron, `--tree-elbow-y` from the host's top. The host is the table cell (`td`) or an
 *   element with `.tree-host`, so a line also runs the whole height of a row a taller neighbouring cell has made tall.
 * - A row of text aligns its chevron with the first line of its text; a row holding a field (`align="field"`) centres the
 *   chevron on the field, and the host is then the row alone.
 * - A leaf keeps the chevron's width (`TreeToggleGap`) so names of one level line up; a list with no branch passes
 *   `reserveToggle={false}` so a flat list is not indented.
 * - The lines are hidden where table rows stack as cards (under 720px); the indentation stays.
 *
 * External dependencies: `TreeToggle`, `treeGuides`; styles are the `.tree-*` rules in `styles/theme.css`.
 */
import type { CSSProperties, ReactNode } from "react";

import type { TreeGuide } from "./treeGuides";
import { TreeToggle, TreeToggleGap } from "./TreeToggle";

const LEVELS = (depth: number): number[] => Array.from({ length: depth }, (_, i) => i + 1);

/** The class of the line of one level, or `null` where that level draws none in this row. */
function lineClass(guide: TreeGuide, own: boolean, leaf: boolean): string | null {
  if (guide === "none") return null;
  return [
    "tree-row__line", guide === "end" && "tree-row__line--end", own && "tree-row__line--own", own && leaf && "tree-row__line--leaf",
  ].filter(Boolean).join(" ");
}

/**
 * One row of a tree.
 *
 * @param depth The row's depth (0 for a root).
 * @param guides The state of each level's line in this row, from `treeGuides` (one per level up to `depth`).
 * @param hasChildren Whether the row has child rows; it then has a fold control.
 * @param expanded Whether its children are shown.
 * @param onToggle Called when the fold control is pressed (required with `hasChildren`).
 * @param name The row's plain-text name, for the fold control's accessible name ("Collapse <name>").
 * @param toggleLabel The fold control's whole accessible name, where it must say more (a count of the folded rows).
 * @param reserveToggle Whether a leaf keeps the chevron's width (default true).
 * @param align `text` (default) aligns the chevron with the first line of text; `field` centres it on a row of controls.
 * @param children The row's own content.
 * @returns The row; place it in a table cell or in an element with the `tree-host` class.
 */
export function TreeRow({
  depth, guides, hasChildren = false, expanded = false, onToggle, name, toggleLabel, reserveToggle = true, align = "text", children,
}: {
  depth: number;
  guides: readonly TreeGuide[];
  hasChildren?: boolean;
  expanded?: boolean;
  onToggle?: () => void;
  name: string;
  toggleLabel?: string;
  reserveToggle?: boolean;
  align?: "text" | "field";
  children: ReactNode;
}) {
  return (
    <span className={`tree-row${align === "field" ? " tree-row--field" : ""}`} style={{ ["--tree-depth" as string]: depth } as CSSProperties}>
      {LEVELS(depth).map((level) => {
        const line = lineClass(guides[level - 1] ?? "none", level === depth, !hasChildren);
        return (
          <span key={level} className="tree-row__level" aria-hidden="true">
            {line && <span className={line} />}
          </span>
        );
      })}
      {(hasChildren || reserveToggle) && (
        <span className="tree-row__lead">
          {hasChildren ? <TreeToggle expanded={expanded} name={name} label={toggleLabel} onToggle={onToggle ?? (() => undefined)} /> : <TreeToggleGap />}
          {hasChildren && expanded && <span className="tree-row__stem" aria-hidden="true" />}
        </span>
      )}
      <span className="tree-row__body">{children}</span>
    </span>
  );
}

/**
 * A panel under a row (its details), drawn level with the row's name and carrying the lines that pass behind it.
 *
 * @param depth The depth of the row the panel belongs to.
 * @param guides The row's guides, from `treeGuides`.
 * @param childrenBelow Whether the row's child rows follow the panel (the line of its own chevron continues).
 * @param reserveToggle Whether the row keeps the chevron's width, as it does (default true).
 * @param children The panel's content.
 * @returns A block for the `tree-host` element of the row, under the row.
 */
export function TreeRowDetails({
  depth, guides, childrenBelow = false, reserveToggle = true, children,
}: { depth: number; guides: readonly TreeGuide[]; childrenBelow?: boolean; reserveToggle?: boolean; children: ReactNode }) {
  return (
    <div className="tree-row tree-row--details">
      {LEVELS(depth).map((level) => (
        <span key={level} className="tree-row__level" aria-hidden="true">
          {guides[level - 1] === "through" && <span className="tree-row__line" />}
        </span>
      ))}
      {reserveToggle && (
        <span className="tree-row__lead" aria-hidden="true">{childrenBelow && <span className="tree-row__stem tree-row__stem--through" />}</span>
      )}
      <div className="tree-row__body tree-row__body--details">{children}</div>
    </div>
  );
}
