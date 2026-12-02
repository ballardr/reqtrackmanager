/**
 * Module: modules/projectPageTabs
 *
 * The tabs installed modules add to a core project page (`TierAModuleDefinition.projectPageTabs`), so a core page draws
 * them without importing a module.
 *
 * Responsibilities:
 * - Pick the tabs of one page whose module is enabled for the project and whose sub-component is in effect.
 * - List every declared tab key of a page, for reading the tab named in the address.
 *
 * Dependencies: `modules/registry`, the project's enabled-modules list.
 */
import type { ModuleNavEntry } from "../api/types";
import { installedModules } from "./registry";
import type { ProjectPageTabDef, ProjectTabbedPage, TierAModuleDefinition } from "./types";

/**
 * @param enabledModules The project's enabled modules, with the sub-components that are off.
 * @param page The core page being drawn.
 * @param modules The installed modules; a story passes its own.
 * @returns The tabs that apply to the project, in module order.
 */
export function projectPageTabs(
  enabledModules: ModuleNavEntry[], page: ProjectTabbedPage, modules: TierAModuleDefinition[] = installedModules,
): ProjectPageTabDef[] {
  return modules.flatMap((module) => {
    const enabled = enabledModules.find((entry) => entry.module_key === module.key);
    if (!enabled) return [];
    const off = enabled.disabled_sub_components ?? [];
    return (module.projectPageTabs ?? []).filter(
      (tab) => tab.page === page && (!tab.subComponent || !off.includes(tab.subComponent)),
    );
  });
}

/**
 * @param page The core page.
 * @returns The keys of every tab any installed module declares for the page, enabled or not.
 */
export function declaredProjectPageTabKeys(page: ProjectTabbedPage): string[] {
  return installedModules.flatMap((module) => module.projectPageTabs ?? []).filter((tab) => tab.page === page).map((tab) => tab.key);
}
