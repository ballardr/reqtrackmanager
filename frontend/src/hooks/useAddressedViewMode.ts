/**
 * Module: hooks/useAddressedViewMode
 *
 * The view of a record list (tiles, list, tree, matrix), remembered for each page and person, that an address may also
 * name (`?view=tree`).
 *
 * Design decisions: an address opens its view without changing what is remembered, so following a link does not change how
 * the page opens next time. Pressing a view button remembers the view and removes the parameter.
 *
 * Dependencies: `useViewMode`, `useUrlChoice`.
 */
import { useViewMode, type ViewMode } from "../components/ViewToggle";
import { useUrlChoice } from "./useUrlFilter";

/**
 * @param pageKey Names the page; the choice is remembered under it.
 * @param offered The views the page offers. A remembered view that is not one of them reads as the list.
 * @returns `mode`, the view to draw; `choose`, which a view button calls; `remembered`, the person's own choice; and `show`,
 *   which opens a view through the address and leaves the remembered one as it is.
 */
export function useAddressedViewMode(pageKey: string, offered: readonly ViewMode[]) {
  const [asked, setAsked] = useUrlChoice("view", offered);
  const [stored, setStored] = useViewMode(pageKey, "list");
  const remembered: ViewMode = offered.includes(stored) ? stored : "list";
  return {
    mode: asked || remembered,
    remembered,
    choose: (next: ViewMode) => { setAsked(""); setStored(next); },
    show: (next: ViewMode) => setAsked(next === remembered ? "" : next),
  };
}
