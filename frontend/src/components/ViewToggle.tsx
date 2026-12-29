import { GitBranch, Grid3x3, LayoutGrid, List, Table2, type LucideIcon } from "lucide-react";

import { useUiPreference } from "../hooks/useUiPreference";

export type ViewMode = "tiles" | "list" | "tree" | "matrix" | "grid";

/** Every view, in the order its button stands. */
const VIEWS: readonly { mode: ViewMode; label: string; icon: LucideIcon }[] = [
  { mode: "tiles", label: "Tile view", icon: LayoutGrid },
  { mode: "list", label: "List view", icon: List },
  { mode: "tree", label: "Tree view", icon: GitBranch },
  { mode: "matrix", label: "Matrix view", icon: Grid3x3 },
  { mode: "grid", label: "Grid view", icon: Table2 },
];

/** Reads and writes a per-page tile, list or tree view preference, keyed `view_mode:<pageKey>` in the user's
 * `ui_preferences` bag, synced server-side (see `useUiPreference`) so it follows the person across devices. */
export function useViewMode(pageKey: string, defaultMode: ViewMode = "tiles"): [ViewMode, (mode: ViewMode) => void] {
  const [stored, setStored] = useUiPreference<string>(`view_mode:${pageKey}`, defaultMode);
  const mode = VIEWS.find((view) => view.mode === stored)?.mode ?? defaultMode;
  return [mode, setStored];
}

/**
 * `showTreeOption` (hierarchical projects, docs/decisions.md): the tree button renders only when the page's current
 * project set contains a parent/child relationship, since a tree mode with nothing to show a hierarchy for means nothing
 * (and a curated flat pinboard such as Favourites has none). A page on tree mode when it becomes unavailable switches
 * back to list itself (see `ProjectListPage`/`FavouritesPage`).
 *
 * `showTilesOption`: false for a caller whose two real view modes are "tree" and "list" only
 * (`RequirementTree.tsx`'s authoring tree versus scanning list), where tiles mean nothing. Defaults `true`.
 *
 * `showMatrixOption`: a list whose records can be plotted on two axes (Risks). Off by default.
 *
 * `showGridOption`: a record list whose type has editable columns offers the bulk edit grid (`RecordGrid`, "Pattern: bulk
 * edit grid") as one more view of the same rows. Off by default.
 */
export function ViewToggle({
  mode,
  onChange,
  showTreeOption = false,
  showTilesOption = true,
  showMatrixOption = false,
  showGridOption = false,
}: {
  mode: ViewMode;
  onChange: (mode: ViewMode) => void;
  showTreeOption?: boolean;
  showTilesOption?: boolean;
  showMatrixOption?: boolean;
  showGridOption?: boolean;
}) {
  const offered: Record<ViewMode, boolean> = {
    tiles: showTilesOption, list: true, tree: showTreeOption, matrix: showMatrixOption, grid: showGridOption,
  };
  return (
    <div className="row" style={{ gap: "var(--space-1)" }}>
      {VIEWS.filter((view) => offered[view.mode]).map(({ mode: key, label, icon: Icon }) => (
        <button
          key={key} className={`btn ${mode === key ? "btn-primary" : ""}`} onClick={() => onChange(key)}
          title={label} aria-label={label} aria-pressed={mode === key}
        >
          <Icon />
        </button>
      ))}
    </div>
  );
}
