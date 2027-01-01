/**
 * Module: api/recordRights
 *
 * What the person signed in may do to one record (`GET /projects/{id}/artefacts/{type}/{id}/rights`): the names its type
 * declares on the server (`ModuleDefinition.record_rights`), each the same check its routes enforce.
 *
 * The call is injectable (`RecordRightsApi`) so stories need no network.
 */
import { api } from "./client";

export interface RecordRightsApi {
  /** The rights held on the record. */
  rights(projectId: string, type: string, id: string): Promise<{ rights: string[] }>;
}

/** The live implementation of {@link RecordRightsApi}. */
export const recordRightsApi: RecordRightsApi = {
  rights: (projectId, type, id) => api.get<{ rights: string[] }>(`/api/v1/projects/${projectId}/artefacts/${type}/${id}/rights`),
};
