/**
 * Module: testing/recordAccessFixtures
 *
 * What a story's server answers when a page asks what the reader may do: the rights to a record (`GET
 * .../artefacts/{type}/{id}/rights`), whether they may create a type (`can_copy` of `GET .../records/{type}/columns`) and
 * which files they may mark as confidential (`GET /files/confidential-access`).
 *
 * Responsibilities:
 * - `answerRecordAccess`: the first line of a story's own `api.get` mock; by default the reader may do everything, so a
 *   story about something else shows every control.
 * - `asReader`: narrows a mock already in place to a reader who holds only the given rights.
 */
import { mocked } from "storybook/test";

import { api } from "../api/client";
import type { EndState } from "../api/endState";
import { buildRecordColumns } from "./recordTablesFixtures";

/** Every right a registered type declares, for a reader who may do everything. */
export const EVERY_RIGHT = [
  "edit", "submit", "approve", "decide", "accept", "resolve", "assess", "review", "set_in_project", "groups", "findings", "officer",
  "save_template",
];

/** What the reader holds: the rights to a record, and whether they may create records. */
export interface ReaderAccess {
  rights?: readonly string[];
  mayCreate?: boolean | ((artefactType: string) => boolean);
  /** Whether they may change the confidential mark of the files asked about. */
  mayMarkFiles?: boolean;
}

/**
 * @param path The address asked for.
 * @param access What the reader holds; everything when omitted.
 * @returns The answer to a question about the reader's access, or undefined for any other address.
 */
export function answerRecordAccess(path: string, access: ReaderAccess = {}): unknown {
  const [base, query = ""] = path.split("?");
  if (base.endsWith("/files/confidential-access")) return { file_ids: access.mayMarkFiles ?? true ? new URLSearchParams(query).getAll("file_id") : [] };
  if (/\/artefacts\/[^/]+\/[^/]+\/rights$/.test(base)) return { rights: [...(access.rights ?? EVERY_RIGHT)] };
  const columns = /\/records\/([^/]+)\/columns$/.exec(base);
  if (!columns) return undefined;
  const { mayCreate = true } = access;
  const allowed = typeof mayCreate === "function" ? mayCreate(columns[1]) : mayCreate;
  return buildRecordColumns({ can_copy: allowed, can_import: allowed });
}

/**
 * Narrows the story's `api.get` mock to a reader holding only `access.rights` (none by default) and, unless it says
 * otherwise, unable to create anything; the server offers them no end-state move without the right to edit. Call it after the story's own mock.
 */
export function asReader(access: ReaderAccess = {}): void {
  const answer = mocked(api.get).getMockImplementation();
  if (!answer) throw new Error("asReader narrows a mock of api.get, which the story has not made yet.");
  const held: ReaderAccess = { rights: [], mayCreate: false, mayMarkFiles: false, ...access };
  mocked(api.get).mockImplementation(async (path, ...rest) => {
    const access = answerRecordAccess(path, held);
    if (access) return access;
    const found = await answer(path, ...rest);
    if (!path.endsWith("/end-state") || held.rights?.includes("edit")) return found;
    return { ...(found as EndState), can_withdraw: false, can_abandon: false, can_reinstate: false, can_restart: false };
  });
}
