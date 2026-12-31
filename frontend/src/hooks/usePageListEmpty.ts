/**
 * Module: hooks/usePageListEmpty
 *
 * Whether the list of a list page holds nothing at all, as opposed to nothing that matches: the `empty` of
 * `useOptionalColumns` for a page that keeps its filters in the address (`useUrlFilter`).
 *
 * Design decisions: any address parameter other than the order and the page's view or tab counts as a filter, so a page
 * needs no list of its own filters and a filter added later is covered.
 *
 * Dependencies: `react-router-dom` (the address).
 */
import { useSearchParams } from "react-router-dom";

/** Parameters that arrange the page and leave no row out. */
const ARRANGEMENT_PARAMS: ReadonlySet<string> = new Set(["sort", "order", "view", "tab"]);

/**
 * @param rows The rows the server returned for the page's filters, or `null` while they are loading.
 * @returns True once the rows are loaded, there are none and the address holds no filter.
 */
export function usePageListEmpty(rows: readonly unknown[] | null | undefined): boolean {
  const [params] = useSearchParams();
  return rows?.length === 0 && [...params.keys()].every((key) => ARRANGEMENT_PARAMS.has(key));
}
