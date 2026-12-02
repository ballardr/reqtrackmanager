/**
 * Module: api/recordExtensions
 *
 * What installed modules add to every record type's lists, read from the generic
 * `GET /projects/{id}/records/{type}/extensions`: the named list filters the project offers, the contributed read-only
 * columns the asked records use, and per record its cells and the filters it matches. Core names no module, filter or
 * column; each arrives as data.
 *
 * Dependencies: `api/client`, `utils/idBatches`.
 */
import { inIdBatches } from "../utils/idBatches";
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

export const recordExtensionsApi: RecordExtensionsApi = {
  async get(projectId, recordType, recordIds) {
    const url = `/api/v1/projects/${projectId}/records/${encodeURIComponent(recordType)}/extensions`;
    // With no record to name, one request still reads the filters the list offers.
    const parts = recordIds.length === 0
      ? [await api.get<RecordExtensions>(url)]
      : await inIdBatches(recordIds, (ids) =>
        api.get<RecordExtensions>(`${url}?${new URLSearchParams(ids.map((id) => ["record_id", id])).toString()}`));
    const columns = new Map(parts.flatMap((part) => part.columns).map((column) => [column.key, column]));
    return {
      filters: parts[0].filters,
      columns: [...columns.values()],
      rows: Object.assign({}, ...parts.map((part) => part.rows)) as Record<string, RecordExtensionRow>,
    };
  },
};
