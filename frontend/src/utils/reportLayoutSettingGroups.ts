/**
 * Module: utils/reportLayoutSettingGroups
 *
 * The one arrangement of a layout's own settings, shared by the Blocks view's
 * layout panel and the text view's page setup dialog.
 * - `LAYOUT_SETTING_GROUPS`: groups, order and whether each starts open;
 *   `groupOfField` places a field (by key) in one, with an "other" group for a
 *   field the table does not know, so a server-added field is never lost.
 * - `pageSetupChanges` / `anySettingChanged`: how many page setup settings per group
 *   differ from defaults, which marks the page setup button.
 * Design: arrangement only; the server's field catalogue stays the source of
 * which settings exist, this table says where each one sits.
 */
import type { BlockField } from "../api/reportLayouts";
import type { PageSetup } from "./reportPageSetup";

export const LAYOUT_SETTING_GROUP_KEYS = ["page", "margins", "header", "footer", "look", "variables", "tables", "styles", "other"] as const;
export type LayoutSettingGroupKey = (typeof LAYOUT_SETTING_GROUP_KEYS)[number];

/**
 * The groups in the order they are drawn. Every group is collapsible and starts closed (the settings are mostly set once
 * and forgotten); `opensOnNewLayout` groups, the page size and margins, start open on a layout that has not been
 * published beyond its first version so its first setup is not hidden.
 */
export const LAYOUT_SETTING_GROUPS: readonly { key: LayoutSettingGroupKey; opensOnNewLayout: boolean }[] = [
  { key: "page", opensOnNewLayout: true },
  { key: "margins", opensOnNewLayout: true },
  { key: "header", opensOnNewLayout: false },
  { key: "footer", opensOnNewLayout: false },
  { key: "look", opensOnNewLayout: false },
  { key: "variables", opensOnNewLayout: false },
  { key: "tables", opensOnNewLayout: false },
  { key: "styles", opensOnNewLayout: false },
  { key: "other", opensOnNewLayout: false },
];

const GROUP_OF_FIELD: Record<string, LayoutSettingGroupKey> = {
  orientation: "page", page_size: "page", mirror_margins: "page",
  margins: "margins",
  header: "header", footer: "footer",
  palette: "look", styles: "look", embed_fonts: "look", table_header_fill: "look", table_header_text: "look",
  run_scope: "variables", file_name: "variables", variables: "variables",
  repeat_table_header: "tables", align_tables: "tables", contents_sheet: "tables",
  page_styles: "styles",
};

/** The group a layout field sits in; a key this table does not list goes to "other". */
export function groupOfField(key: string): LayoutSettingGroupKey {
  return GROUP_OF_FIELD[key] ?? "other";
}

/** The fields split into the non-empty groups, in drawing order. */
export function groupLayoutFields(fields: readonly BlockField[]): { key: LayoutSettingGroupKey; fields: BlockField[] }[] {
  return LAYOUT_SETTING_GROUPS
    .map((group) => ({ key: group.key, fields: fields.filter((f) => groupOfField(f.key) === group.key) }))
    .filter((group) => group.fields.length > 0);
}

/** How many settings of each group a page setup (read from the text) sets away from their default. */
export function pageSetupChanges(setup: PageSetup): Partial<Record<LayoutSettingGroupKey, number>> {
  const count = (flags: boolean[]) => flags.filter(Boolean).length;
  const counts = {
    page: count([setup.orientation !== "portrait", setup.size !== "A4", setup.mirror]),
    margins: count([Object.keys(setup.margins).length > 0]),
    look: count([setup.tableHeadings?.fill !== undefined, setup.tableHeadings?.text !== undefined]),
    header: count([setup.header !== undefined]),
    footer: count([setup.footer !== undefined]),
    tables: count([setup.repeatHeader === false, setup.alignTables === false]),
    styles: setup.styles.length,
  };
  return Object.fromEntries(Object.entries(counts).filter(([, n]) => n > 0));
}

/** Whether any group differs from its defaults (the page setup button's mark). */
export function anySettingChanged(changes: Partial<Record<LayoutSettingGroupKey, number>>): boolean {
  return Object.values(changes).some((n) => (n ?? 0) > 0);
}
