/**
 * Module: api/groupHistory
 *
 * Calls for the change history of groups: one organisation group, one project group, or every group of an
 * organisation (deleted groups included), as a filtered page and a CSV file.
 *
 * Design decisions: the filters are sent as one query that the page and the export share, so the file holds what the
 * screen shows. {@link GroupHistoryApi} is injectable so stories stay off the network.
 */
import { api } from "./client";
import type { GroupHistoryPage, Principal } from "./types";

/** The narrowing of a read; every field is optional. */
export interface GroupHistoryQuery {
  /** UTC instants. */
  since?: string;
  until?: string;
  categories?: string[];
  /** User ids: changes made by, or naming, any of them. */
  people?: string[];
  /** Whether the oldest change comes first (default newest first). */
  oldestFirst?: boolean;
}

/** The calls a history panel makes; injectable for stories. */
export interface GroupHistoryApi {
  page(basePath: string, query: GroupHistoryQuery, offset: number, limit: number): Promise<GroupHistoryPage>;
  exportFile(basePath: string, query: GroupHistoryQuery): Promise<Blob>;
  /** Names the people of a filter restored from a link; a person outside the organisation is left out. */
  people(organizationId: string, ids: string[]): Promise<Principal[]>;
}

/** The query string of a read. */
function search(query: GroupHistoryQuery): URLSearchParams {
  const params = new URLSearchParams();
  if (query.since) params.set("since", query.since);
  if (query.until) params.set("until", query.until);
  query.categories?.forEach((category) => params.append("category", category));
  query.people?.forEach((person) => params.append("person", person));
  if (query.oldestFirst) params.set("order", "asc");
  return params;
}

/** The address of a group's history under the API. */
export const orgGroupHistoryPath = (organizationId: string, groupId: string) =>
  `/api/v1/orgs/${organizationId}/groups/${groupId}/history`;
export const projectGroupHistoryPath = (projectId: string, groupId: string) =>
  `/api/v1/projects/${projectId}/groups/${groupId}/history`;
/** The address of the history of every group of an organisation. */
export const orgGroupHistoryAllPath = (organizationId: string) => `/api/v1/orgs/${organizationId}/group-history`;

/** The live implementation of {@link GroupHistoryApi}. */
export const groupHistoryApi: GroupHistoryApi = {
  page: (basePath, query, offset, limit) => {
    const params = search(query);
    params.set("limit", String(limit));
    params.set("offset", String(offset));
    return api.get<GroupHistoryPage>(`${basePath}?${params.toString()}`);
  },
  exportFile: (basePath, query) => api.getForBlob(`${basePath}/export?${search(query).toString()}`),
  people: (organizationId, ids) => {
    const params = new URLSearchParams();
    ids.forEach((id) => params.append("person", id));
    return api.get<Principal[]>(`/api/v1/orgs/${organizationId}/group-history/people?${params.toString()}`);
  },
};
