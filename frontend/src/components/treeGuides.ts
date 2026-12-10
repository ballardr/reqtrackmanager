/**
 * Module: components/treeGuides
 *
 * Works out which guide lines a tree row draws, from the depth of every visible row in order.
 *
 * Responsibilities:
 * - For each row, name the state of the line of each level from 1 to the row's depth: `through` (the line continues past
 *   the row), `end` (the line stops at the row's own elbow) or `none` (the line ended in an earlier row).
 *
 * Design decisions:
 * - Level `n` is the line down the children of the nearest ancestor at depth `n - 1`; it runs from that ancestor's
 *   chevron to the elbow of its last child, so it never runs on beside the grandchildren of that last child.
 * - Pure and order-based: the caller passes only the rows that are visible, so a folded branch draws no line.
 *
 * External dependencies: none.
 */

/** The state of one level's line in one row. */
export type TreeGuide = "through" | "end" | "none";

/**
 * @param depths The depth of each visible row in display order (0 for a root).
 * @returns For each row, one state per level from 1 to the row's depth.
 */
export function treeGuides(depths: readonly number[]): TreeGuide[][] {
  const later: boolean[] = [];
  const result: TreeGuide[][] = new Array<TreeGuide[]>(depths.length);
  for (let i = depths.length - 1; i >= 0; i -= 1) {
    const depth = depths[i];
    const row: TreeGuide[] = [];
    for (let level = 1; level <= depth; level += 1) {
      if (later[level]) row.push("through");
      else row.push(level === depth ? "end" : "none");
    }
    result[i] = row;
    later[depth] = true;
    for (let level = depth + 1; level < later.length; level += 1) later[level] = false;
  }
  return result;
}
