/**
 * Module: modules/workflow_capture/FlowGraphCell
 *
 * One row's piece of the outline's branch graph: the dot for the step and, for every connection that passes through the
 * row, the part of its line the row draws (`flowGraph`), so the lines of neighbouring rows meet whatever the rows' heights.
 *
 * Responsibilities:
 * - Draw the step's dot, the main sequence arriving and leaving, and each branch's start, through or end part with its
 *   arrowhead, and the count of connections hidden past the lane cap.
 * - Draw a connection run through an expanded parent's sub-steps lighter than a connection of its own.
 * - Mark each line with its connection's key (`data-flow-edge`) so the outline can highlight it and open its editor.
 *
 * Design decisions:
 * - Presentational and hidden from assistive technology: the connections are read as text in the step's connections card
 *   and its panel, so the picture adds nothing a screen reader needs.
 * - The kind is never carried by colour alone: a failure line is dashed and a message or association line dotted, as well
 *   as coloured, and an association has no arrowhead.
 * - Nothing is measured. A line's place comes from the lane number and the row's own box (`flowGraph.css`), the dot sits
 *   level with the chevron's centre of the same row (`--tree-pad-y`).
 *
 * External dependencies: `flowGraph`, `flowGraph.css`.
 */
import type { CSSProperties } from "react";

import type { PlacedEdge, RowGraph } from "./flowGraph";
import "./flowGraph.css";

const lineClass = (edge: PlacedEdge, active: ReadonlySet<PlacedEdge>) =>
  `flow-piece flow-piece--${edge.kind}${edge.through ? " flow-piece--through" : ""}${active.has(edge) ? " is-active" : ""}`;

/**
 * @param graph What the row draws.
 * @param laneCount The lanes drawn by the whole graph, which sets the column's width.
 * @param active The connections to highlight.
 * @param dotActive Whether the row is one the highlighted connections touch.
 * @param clickable Whether a line opens its connection's editor (the cursor shows it).
 * @returns The row's drawing, for a table cell.
 */
export function FlowGraphCell({
  graph, laneCount, active, dotActive, clickable,
}: { graph: RowGraph; laneCount: number; active: ReadonlySet<PlacedEdge>; dotActive: boolean; clickable: boolean }) {
  const lane = (n: number) => ({ ["--lane" as string]: n }) as CSSProperties;
  const { up, down } = graph;
  return (
    <div className={`flow-cell${clickable ? " flow-cell--clickable" : ""}`} aria-hidden="true" style={{ ["--flow-lanes" as string]: laneCount } as CSSProperties}>
      <span className="flow-cell__plane">
        {up && <span className={`${lineClass(up, active)} flow-line flow-line--up`} data-flow-edge={up.key} />}
        {down && <span className={`${lineClass(down, active)} flow-line flow-line--down`} data-flow-edge={down.key} />}
        {up && up.kind !== "association" && <span className={`${lineClass(up, active)} flow-arrow flow-arrow--down`} />}
        {graph.branches.map(({ edge, lane: n, part, arrow }) => {
          const piece = lineClass(edge, active);
          return (
            <span key={`${edge.key}:${n}:${part}`} style={lane(n)} className="flow-branch" data-flow-edge={edge.key}>
              {part === "start" && <span className={`${piece} flow-elbow flow-elbow--start`} data-flow-edge={edge.key} />}
              {part === "start" && <span className={`${piece} flow-vertical flow-vertical--below`} data-flow-edge={edge.key} />}
              {part === "through" && <span className={`${piece} flow-vertical flow-vertical--through`} data-flow-edge={edge.key} />}
              {part === "end" && <span className={`${piece} flow-vertical flow-vertical--above`} data-flow-edge={edge.key} />}
              {part === "end" && <span className={`${piece} flow-elbow flow-elbow--end`} data-flow-edge={edge.key} />}
              {arrow && <span className={`${piece} flow-arrow flow-arrow--left`} />}
            </span>
          );
        })}
        <span className={`flow-dot${dotActive ? " is-active" : ""}`} />
        {graph.hidden > 0 && <span className="flow-more">+{graph.hidden}</span>}
      </span>
    </div>
  );
}
