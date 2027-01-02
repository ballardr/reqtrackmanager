/**
 * Module: api/recordRights
 *
 * What the person signed in may do to one record (`GET .../artefacts/{type}/{id}/rights`, in a project or, for a record
 * the organisation owns, in the organisation): the names its type declares on the server (`ModuleDefinition.record_rights`), each the same check its routes enforce.
 *
 * The call is injectable (`RecordRightsApi`) so stories need no network.
 */
import { api } from "./client";
import type { RecordOwner } from "./recordTables";

export interface RecordRightsApi {
  /** The rights held on the record. */
  rights(owner: RecordOwner, type: string, id: string): Promise<{ rights: string[] }>;
}

/** The live implementation of {@link RecordRightsApi}. */
export const recordRightsApi: RecordRightsApi = {
  rights: (owner, type, id) => api.get<{ rights: string[] }>(
    `/api/v1/${"projectId" in owner ? `projects/${owner.projectId}` : `orgs/${owner.organizationId}`}/artefacts/${type}/${id}/rights`,
  ),
};
