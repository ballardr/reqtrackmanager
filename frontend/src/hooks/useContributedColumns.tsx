/**
 * Module: hooks/useContributedColumns
 *
 * The columns modules add to any record list of a project, resolved for the rows the list is showing.
 *
 * Responsibilities:
 * - Read the generic record extensions (`api/recordExtensions`, the link columns) and each enabled module's
 *   `recordListColumns` for the rows, grouped by the project each row belongs to and its record type, so a list widened
 *   to related projects or mixing types is filled correctly.
 * - Offer only the columns some row has a value in, and remember per person which the person has shown or hidden
 *   (`column_contributed_<key>` in `ui_preferences`).
 *
 * Design decisions:
 * - The choice is stored as one override per column rather than the list of shown columns, so a column that appears later
 *   starts in its default state even for a person who has chosen the list's own columns.
 * - Link columns start hidden (there is one per link phrase); a module's own column starts shown.
 * - These columns are not sortable: their values are read for the rows on screen after the list is ordered, a list that
 *   pages orders on the server, and a link cell holds several records with no single order.
 * - A failed read shows no column: the extra is secondary to the list.
 * - Values are read again when the relations between records change (`api/recordChanges`).
 *
 * Dependencies: `modules/registry`, `api/recordExtensions`, `api/recordChanges`, `LinkedRecordsCell`.
 */
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";

import type { ProjectScopedRow } from "../api/projectScope";
import { useRecordRelationsVersion } from "../api/recordChanges";
import { recordExtensionsApi, type ContributedColumnInfo, type RecordExtensionRow } from "../api/recordExtensions";
import type { DirectoryColumn } from "../components/DirectoryTable";
import { LinkedRecordsCell } from "../components/LinkedRecordsCell";
import { useAuth } from "../context/AuthContext";
import { useStrings } from "../context/TerminologyContext";
import { installedModules } from "../modules/registry";
import type { RecordListColumnDef } from "../modules/types";
import { useLatest } from "./useLatest";
import { useProjectEnabledModules } from "./useProjectEnabledModules";

/** What a list tells the hook about its rows. */
export interface ListRecords<Row> {
  /** The project the list is opened in; `undefined` turns the reads off. */
  projectId: string | undefined;
  /** The record type of the rows, or (a list of several types) a function giving each row's type. */
  artefactType: string | ((row: Row) => string);
  rows: readonly Row[] | null | undefined;
  rowId: (row: Row) => string;
  /** Offers the Components column in the chooser, off until the person chooses it, for a list with no room to spare. Such a
   * list passes the hook's `componentsShown` to its table; any other list draws the column whenever a row has a place. */
  componentsOptional?: boolean;
}

/** The Components column's id in the stored choice. */
const COMPONENTS_ID = "components";

interface Group {
  projectId: string;
  artefactType: string;
  ids: string[];
}

interface Loaded {
  key: string;
  links: ContributedColumnInfo[];
  linkRows: Record<string, RecordExtensionRow>;
  modules: { id: string; label: string; cells: Record<string, ReactNode> }[];
}

const NOTHING: Loaded = { key: "", links: [], linkRows: {}, modules: [] };

/** The project a row belongs to: its own for a row of a related project. */
function projectOf(row: unknown, listProjectId: string): string {
  return (row as ProjectScopedRow).from_project_id ?? listProjectId;
}

/** The rows grouped by project and record type, in a stable order. */
function groupRows<Row>(records: ListRecords<Row> | undefined): Group[] {
  if (!records?.projectId || !records.rows) return [];
  const groups = new Map<string, Group>();
  for (const row of records.rows) {
    const projectId = projectOf(row, records.projectId);
    const artefactType = typeof records.artefactType === "string" ? records.artefactType : records.artefactType(row);
    const key = `${projectId}|${artefactType}`;
    const group = groups.get(key) ?? { projectId, artefactType, ids: [] };
    group.ids.push(records.rowId(row));
    groups.set(key, group);
  }
  return [...groups.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([, group]) => ({ ...group, ids: [...group.ids].sort() }));
}

async function loadGroups(groups: Group[], columns: { id: string; def: RecordListColumnDef }[]): Promise<Omit<Loaded, "key">> {
  const [extensions, modules] = await Promise.all([
    Promise.all(groups.map((g) => recordExtensionsApi.get(g.projectId, g.artefactType, g.ids).catch(() => null))),
    Promise.all(columns.map(async ({ id, def }) => {
      const parts = await Promise.all(
        groups.map((g) => def.load(g.projectId, g.artefactType, g.ids).catch(() => ({} as Record<string, ReactNode>))),
      );
      return { id, label: def.label, cells: Object.assign({}, ...parts) as Record<string, ReactNode> };
    })),
  ]);
  const found = extensions.flatMap((one) => (one ? [one] : []));
  return {
    links: [...new Map(found.flatMap((one) => one.columns).map((column) => [column.key, column])).values()],
    linkRows: Object.assign({}, ...found.map((one) => one.rows)) as Record<string, RecordExtensionRow>,
    modules: modules.filter((column) => Object.keys(column.cells).length > 0),
  };
}

/**
 * @param key Names the list, as `useOptionalColumns`' key.
 * @param records The list's rows; omit for a list that holds no records.
 * @returns The contributed columns: `all` (id, label), `visible` (shown ids), `columns` (the shown `DirectoryColumn`s),
 *   `toggle`, `reset` and `isDefault`, for a column chooser, and `componentsShown`, whether the table draws its Components column.
 */
export function useContributedColumns<Row>(key: string, records: ListRecords<Row> | undefined) {
  const strings = useStrings();
  const { user, setUiPreference } = useAuth();
  const { modules, loaded: modulesLoaded } = useProjectEnabledModules(records?.projectId ?? null);
  const version = useRecordRelationsVersion();
  const groups = groupRows(records);
  const enabled = modules.map((m) => m.module_key).sort().join(",");
  // Nothing is read until the enabled modules are known, so the rows are asked about once.
  const request = groups.length === 0 || !modulesLoaded ? "" : `${version}/${enabled}/${groups.map((g) => `${g.projectId}|${g.artefactType}|${g.ids.join(",")}`).join(";")}`;
  const latestGroups = useLatest(groups);
  const [loaded, setLoaded] = useState<Loaded>(NOTHING);

  useEffect(() => {
    if (request === "") return;
    let active = true;
    const offered = installedModules
      .filter((m) => enabled.split(",").includes(m.key))
      .flatMap((m) => (m.recordListColumns ?? []).map((def) => ({ id: `${m.key}:${def.key}`, def })));
    void loadGroups(latestGroups.current ?? [], offered).then((answer) => active && setLoaded({ key: request, ...answer }));
    return () => {
      active = false;
    };
  }, [request, enabled, latestGroups]);

  // The last answer stays on screen while the next one is read, so columns do not come and go as rows change.
  const answer = request === "" ? NOTHING : loaded;
  const prefKey = `column_contributed_${key}`;
  const stored = user?.ui_preferences[prefKey];
  const overrides = useMemo(
    () => (stored && typeof stored === "object" && !Array.isArray(stored) ? (stored as Record<string, boolean>) : {}),
    [stored],
  );

  const all = [
    ...(records?.componentsOptional ? [{ id: COMPONENTS_ID, label: strings.placements.label, shownByDefault: false }] : []),
    ...answer.modules.map((column) => ({ id: column.id, label: column.label, shownByDefault: true })),
    ...answer.links.map((column) => ({ id: `links:${column.key}`, label: column.label, shownByDefault: false })),
  ];
  const visible = all.filter((column) => overrides[column.id] ?? column.shownByDefault).map((column) => column.id);

  const toggle = useCallback(
    (id: string, shown: boolean) => setUiPreference(prefKey, { ...overrides, [id]: shown }),
    [overrides, prefKey, setUiPreference],
  );
  const reset = useCallback(() => setUiPreference(prefKey, null), [prefKey, setUiPreference]);

  const columns: DirectoryColumn<Row>[] = [];
  for (const column of answer.modules) {
    if (visible.includes(column.id) && records) {
      columns.push({ key: column.id, label: column.label, optional: true, render: (row) => column.cells[records.rowId(row)] ?? "—" });
    }
  }
  for (const column of answer.links) {
    if (visible.includes(`links:${column.key}`) && records) {
      columns.push({
        key: `links:${column.key}`, label: column.label, optional: true,
        render: (row) => (
          <LinkedRecordsCell
            cell={answer.linkRows[records.rowId(row)]?.cells[column.key]}
            projectId={projectOf(row, records.projectId ?? "")} label={column.label}
          />
        ),
      });
    }
  }

  const componentsShown = !records?.componentsOptional || visible.includes(COMPONENTS_ID);
  return { all, visible, columns, componentsShown, toggle, reset, isDefault: all.every((column) => overrides[column.id] === undefined) };
}
