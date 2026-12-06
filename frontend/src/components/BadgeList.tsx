/**
 * Module: components/BadgeList
 *
 * The one row of badges beside a name in a table cell (Service, a review flag, a type): the badges wrap onto further lines
 * under the name instead of squeezing it.
 *
 * Design decisions:
 * - Each badge is `flex: none`, so it keeps its own shape; the row wraps with a fixed gap.
 * - The name is given its own line by the caller (`CellText`), so a long name never shares a line with a badge.
 * - It draws nothing for no badges, so a cell with none keeps the height of its name.
 */
import { Children, type ReactNode } from "react";

/**
 * @param children The badges (a `Badge`, or a `Tooltip` around one). Falsy children are skipped.
 */
export function BadgeList({ children }: { children: ReactNode }) {
  const badges = Children.toArray(children);
  if (badges.length === 0) return null;
  return (
    <span className="badge-list">
      {badges.map((badge, index) => <span key={index} className="badge-list__item">{badge}</span>)}
    </span>
  );
}
