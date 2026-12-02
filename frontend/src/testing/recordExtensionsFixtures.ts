/**
 * Module: testing/recordExtensionsFixtures
 *
 * Story data for what modules add to every record list: the "Orphans only" filter, one link column and, per record, its
 * cells and matches.
 */
import type { RecordExtensions, RecordExtensionsApi } from "../api/recordExtensions";

export const ORPHAN_FILTER = {
  key: "orphans", label: "Orphans only", badge: "Orphan", description: "Records with no link to any record that exists and is not archived.",
};

export function buildRecordExtensions(overrides: Partial<RecordExtensions> = {}): RecordExtensions {
  return {
    filters: [ORPHAN_FILTER],
    columns: [{ key: "links_derives_from", label: "Derives from" }],
    rows: {
      "req-1": {
        cells: {
          links_derives_from: {
            references: [{ artefact_type: "requirement", record_id: "req-9", text: "REQ-009", project_id: "p-1" }], hidden: 1,
          },
        },
        flags: [],
      },
      "req-2": { cells: {}, flags: ["orphans"] },
    },
    ...overrides,
  };
}

/** An extensions API answering every read with `answer`. */
export function buildRecordExtensionsApi(answer: RecordExtensions = buildRecordExtensions()): RecordExtensionsApi {
  return { get: async () => answer };
}
