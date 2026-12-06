/**
 * Module: hooks/useUnfilteredTotal
 *
 * The count of a server-paged list before any search or filter, for its result count ("Showing 3 matching · 57 total")
 * when the endpoint reports only the count of the current result.
 *
 * Design decisions:
 * - The count is kept from the last load that had no search or filter, so it is exact while the list is unfiltered and
 *   at least the matching count otherwise (a list first opened already narrowed shows the matching count as its total).
 */
import { useState } from "react";

/**
 * @param total The count of the rows the current search and filters match.
 * @param narrowed Whether a search or filter is in use.
 * @returns The count of the rows with no search or filter, as far as it is known.
 */
export function useUnfilteredTotal(total: number, narrowed: boolean): number {
  const [kept, setKept] = useState(total);
  if (!narrowed && kept !== total) setKept(total);
  return narrowed ? Math.max(kept, total) : total;
}
