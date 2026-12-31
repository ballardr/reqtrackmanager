/**
 * Module: utils/endedFilter
 *
 * The rule for when a record list asks the server for ended records (Withdrawn or Abandoned), which it leaves out by default.
 *
 * Responsibilities:
 * - `showsEnded`: true when the list's Show ended filter is on, or when its Status filter names an ended state.
 *
 * Design decisions:
 * - The server applies the same rule to a list or an export that receives a status (`services/ended_filter.shows_ended`); a page
 *   that filters by status in the browser applies it here, or choosing Withdrawn would filter a list that never held one.
 *
 * External dependencies: none.
 */

/** The standard end states that take a record out of a list by default. */
const ENDED_STATUSES: ReadonlySet<string> = new Set(["withdrawn", "abandoned"]);

/**
 * Whether a list includes ended records.
 *
 * @param includeEnded The list's Show ended filter.
 * @param status The status the list is filtered to; empty for all.
 * @returns True when ended records belong in the list's rows.
 */
export function showsEnded(includeEnded: boolean, status: string): boolean {
  return includeEnded || ENDED_STATUSES.has(status);
}
