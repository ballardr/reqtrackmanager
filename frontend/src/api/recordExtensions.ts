/**
 * Module: api/recordExtensions
 *
 * What installed modules add to every record type's lists, read from the generic
 * `GET /projects/{id}/records/{type}/extensions`: the named list filters the project offers, the contributed read-only
 * columns the asked records use, and per record its cells and the filters it matches. Core names no module, filter or
 * column; each arrives as data.
 *
 * Dependencies: `api/client`.
 */
import { api } from "./client";

/** A named filter a module offers every list, such as "Orphans only"; `badge` marks a matching record. */
export interface RecordFilterInfo {
  key: string;
  label: string;
  badge: string;
  description: string;
}

/** A read-only column a module offers every list. */
export interface ContributedColumnInfo {
  key: string;
  label: string;
}

/** A record named in a contributed cell. */
export interface ContributedReference {
  artefact_type: string;
  record_id: string;
  text: string;
  project_id: string | null;
}

/** One contributed cell: the records the viewer may be shown, and how many more there are. */
export interface ContributedCell {
  references: ContributedReference[];
  hidden: number;
}

export interface RecordExtensionRow {
  cells: Record<string, ContributedCell>;
  /** Keys of the filters the record matches. */
  flags: string[];
}

export interface RecordExtensions {
  filters: RecordFilterInfo[];
  columns: ContributedColumnInfo[];
  rows: Record<string, RecordExtensionRow>;
}

/** Injectable calls so stories need no network. */
export interface RecordExtensionsApi {
  get(projectId: string, recordType: string, recordIds: string[]): Promise<RecordExtensions>;
}

/** The most records one request may name (the server's limit). */
export const EXTENSIONS_BATCH = 500;

export const recordExtensionsApi: RecordExtensionsApi = {
  async get(projectId, recordType, recordIds) {
    const url = `/api/v1/projects/${projectId}/records/${encodeURIComponent(recordType)}/extensions`;
    const batches: string[][] = [];
    for (let start = 0; start < recordIds.length; start += EXTENSIONS_BATCH) batches.push(recordIds.slice(start, start + EXTENSIONS_BATCH));
    const parts = await Promise.all(
      (batches.length === 0 ? [[]] : batches).map((ids) => {
        const query = new URLSearchParams(ids.map((id) => ["record_id", id]));
        return api.get<RecordExtensions>(ids.length === 0 ? url : `${url}?${query.toString()}`);
      }),
    );
    const columns = new Map(parts.flatMap((part) => part.columns).map((column) => [column.key, column]));
    return {
      filters: parts[0].filters,
      columns: [...columns.values()],
      rows: Object.assign({}, ...parts.map((part) => part.rows)) as Record<string, RecordExtensionRow>,
    };
  },
};
