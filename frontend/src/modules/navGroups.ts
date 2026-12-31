/**
 * Module: modules/navGroups
 *
 * Page groups of the project navigation (`ManifestNavGroup`): entries that several modules, or one module, declare
 * with the same group key are drawn as one rail entry and their pages share a tab strip. Both views are derived here
 * from the enabled-modules list, so core names no module and the rail and the tabs cannot disagree.
 *
 * Responsibilities:
 * - List the module entries that are in effect for a project (module on, sub-component on).
 * - Fold the members of a group into one rail entry that opens the first member in effect.
 * - Give a page the tabs of its group.
 *
 * Design decisions:
 * - A group with one member in effect is that member's own entry: no label change, no strip.
 * - The rail entry keeps the key of the group's first declared member, so a person's saved rail layout, made before
 *   the group existed, still places it.
 * - A group's rail name is keyed `group:<key>` (the navigation names' key); a member is named by its route.
 */
import type { ManifestNavEntry, ManifestNavGroup, ModuleNavEntry } from "../api/types";

/** Prefix of the navigation-name key of a page group's rail entry (`services.nav_labels.GROUP_KEY_PREFIX`). */
export const GROUP_NAME_PREFIX = "group:";

/** One module navigation entry that is in effect for the project. */
interface InEffectEntry {
  moduleKey: string;
  entry: ManifestNavEntry;
}

/** One rail entry for a module: an entry of its own, or the whole of a page group. */
export interface ModuleRailEntry {
  /** The rail item key (`<module key>:<route>` of the entry, or of the group's first declared member). */
  key: string;
  /** The route the rail entry opens. */
  to: string;
  /** The built-in name: the entry's label, or the group's label. */
  label: string;
  /** What names the entry: its route, or `group:<key>` for a group. */
  nameKey: string;
  /** Icon name of the entry (the first member's, for a group). */
  icon: string | undefined;
  /** Routes of every member of a group in effect (empty for an entry of its own), which also mark the entry active. */
  memberPaths: string[];
}

/** One tab of a group's strip. */
export interface NavGroupTab {
  /** The member's route; the tab key. */
  path: string;
  /** The member's built-in label. */
  label: string;
}

/** The tabs of the group a route belongs to. */
export interface NavGroupTabs {
  group: ManifestNavGroup;
  tabs: NavGroupTab[];
  /** The route of the member the current location is in. */
  active: string;
}

/**
 * @param enabledModules The project's enabled modules with their manifests.
 * @returns Every navigation entry of those modules that is in effect, in module then declaration order.
 */
function entriesInEffect(enabledModules: ModuleNavEntry[]): InEffectEntry[] {
  return enabledModules.flatMap((moduleEntry) => {
    const manifest = moduleEntry.frontend_manifest;
    if (!manifest) return [];
    const entries: ManifestNavEntry[] = [
      {
        nav_label: manifest.nav_label, nav_path: manifest.nav_path, nav_icon: manifest.nav_icon,
        sub_component: manifest.nav_sub_component, sub_components_any: manifest.nav_sub_components_any,
        group: manifest.nav_group,
      },
      ...(manifest.additional_nav_entries ?? []),
    ];
    // An entry whose sub-component is off is hidden: its API routes 404. A page serving several sub-components
    // (`sub_components_any`) goes only when all of them are off.
    const disabled = moduleEntry.disabled_sub_components ?? [];
    return entries
      .filter(
        (entry) =>
          (!entry.sub_component || !disabled.includes(entry.sub_component)) &&
          (!entry.sub_components_any?.length || entry.sub_components_any.some((key) => !disabled.includes(key))),
      )
      .map((entry) => ({ moduleKey: moduleEntry.module_key, entry }));
  });
}

function entryKey(item: InEffectEntry): string {
  return `${item.moduleKey}:${item.entry.nav_path}`;
}

/**
 * @param members The entries of one group in effect.
 * @returns The members in the group's own order (ties keep declaration order).
 */
function inGroupOrder(members: InEffectEntry[]): InEffectEntry[] {
  return members
    .map((item, index) => ({ item, index }))
    .sort((a, b) => (a.item.entry.group?.order ?? 0) - (b.item.entry.group?.order ?? 0) || a.index - b.index)
    .map(({ item }) => item);
}

/**
 * The rail entries the enabled modules contribute, with each page group folded into one.
 *
 * @param enabledModules The project's enabled modules with their manifests.
 * @returns The entries in rail order; a group stands where its first member in effect stood.
 */
export function moduleRailEntries(enabledModules: ModuleNavEntry[]): ModuleRailEntry[] {
  const all = entriesInEffect(enabledModules);
  const byGroup = new Map<string, InEffectEntry[]>();
  for (const item of all) {
    const group = item.entry.group;
    if (group) byGroup.set(group.key, [...(byGroup.get(group.key) ?? []), item]);
  }
  const rail: ModuleRailEntry[] = [];
  const placed = new Set<string>();
  for (const item of all) {
    const group = item.entry.group;
    const members = group ? byGroup.get(group.key) ?? [] : [];
    if (!group || members.length < 2) {
      rail.push({
        key: entryKey(item), to: item.entry.nav_path, label: item.entry.nav_label, nameKey: item.entry.nav_path,
        icon: item.entry.nav_icon, memberPaths: [],
      });
      continue;
    }
    if (placed.has(group.key)) continue;
    placed.add(group.key);
    const ordered = inGroupOrder(members);
    rail.push({
      key: entryKey(ordered[0]), to: ordered[0].entry.nav_path, label: group.label,
      nameKey: `${GROUP_NAME_PREFIX}${group.key}`, icon: ordered[0].entry.nav_icon,
      memberPaths: ordered.map((member) => member.entry.nav_path),
    });
  }
  return rail;
}

/**
 * The tab strip of the group the current page belongs to.
 *
 * @param enabledModules The project's enabled modules with their manifests.
 * @param pathname The current location's path.
 * @returns The group, its tabs and the active one; null when the page is in no group, or the group has one member in effect.
 */
export function navGroupTabs(enabledModules: ModuleNavEntry[], pathname: string): NavGroupTabs | null {
  const all = entriesInEffect(enabledModules);
  // The longest route that contains the location: a detail page is under its list's route.
  const current = all
    .filter((item) => pathname === item.entry.nav_path || pathname.startsWith(`${item.entry.nav_path}/`))
    .sort((a, b) => b.entry.nav_path.length - a.entry.nav_path.length)[0];
  const group = current?.entry.group;
  if (!current || !group) return null;
  const members = inGroupOrder(all.filter((item) => item.entry.group?.key === group.key));
  if (members.length < 2) return null;
  return {
    group,
    tabs: members.map((member) => ({ path: member.entry.nav_path, label: member.entry.nav_label })),
    active: current.entry.nav_path,
  };
}
