/**
 * Fixtures for page groups of the navigation (`modules/navGroups.ts`): the enabled-modules list of a project that has
 * Decisions on beside Context & Strategy, with the group declarations the real modules carry.
 */
import type { ManifestNavEntry, ModuleNavEntry } from "../api/types";

const DECISIONS_GROUP = { key: "decisions", label: "Decisions" } as const;
const STRATEGY_GROUP = { key: "strategy", label: "Strategy" } as const;

function entry(projectId: string, label: string, path: string, subComponent: string, group: ManifestNavEntry["group"]): ManifestNavEntry {
  return {
    nav_label: label, nav_path: `/projects/${projectId}/modules/context_strategy/${path}`, nav_icon: "puzzle",
    sub_component: subComponent, group,
  };
}

/**
 * @param projectId The project whose routes the entries open.
 * @param disabled Context & Strategy sub-components that are off.
 * @param withDecisions Whether the Decisions module is on.
 * @returns The enabled modules: Decisions (when on) and Context & Strategy with its five entries.
 */
export function groupedModules(projectId: string, disabled: string[] = [], withDecisions = true): ModuleNavEntry[] {
  const contextStrategy: ModuleNavEntry = {
    module_key: "context_strategy", name: "Context & Strategy", disabled_sub_components: disabled,
    frontend_manifest: {
      tier: "installed", nav_label: "Strategies", nav_path: `/projects/${projectId}/modules/context_strategy/strategies`,
      nav_icon: "compass", nav_sub_component: "strategy", nav_group: { ...STRATEGY_GROUP, order: 0 },
      frame_url: null, remote_entry_url: null, exposed_module: null,
      additional_nav_entries: [
        entry(projectId, "Future states", "future-states", "future_state", { ...STRATEGY_GROUP, order: 1 }),
        entry(projectId, "Pain points", "pain-points", "pain_point", null),
        entry(projectId, "Guiding principles", "guiding-principles", "guiding_principle", { ...STRATEGY_GROUP, order: 2 }),
        entry(projectId, "Open questions", "open-questions", "open_question", { ...DECISIONS_GROUP, order: 1 }),
      ],
    },
  };
  if (!withDecisions) return [contextStrategy];
  const decisions: ModuleNavEntry = {
    module_key: "decisions", name: "Decisions", disabled_sub_components: [],
    frontend_manifest: {
      tier: "installed", nav_label: "Decisions", nav_path: `/projects/${projectId}/modules/decisions`, nav_icon: "scale",
      nav_group: { ...DECISIONS_GROUP, order: 0 }, frame_url: null, remote_entry_url: null, exposed_module: null,
    },
  };
  // Decisions registers first, so its group stands where Decisions does.
  return [decisions, contextStrategy];
}
