/**
 * Module: api/handles
 *
 * Calls for member handles: the organisation's handle settings and rule, a rule preview, regeneration for chosen people
 * and a member's own handle (`/orgs/{id}/handles/...`, `/orgs/{id}/users/{id}/handle`).
 *
 * {@link HandlesApi} is injectable so stories stay off the network.
 */
import { api } from "./client";
import type { DuplicateGroupName, HandlePreviewRow, HandleSettings, OrgUser } from "./types";

/** The calls the handle surfaces make; injectable for stories. */
export interface HandlesApi {
  settings(organizationId: string): Promise<HandleSettings>;
  saveSettings(organizationId: string, enabled: boolean, selfService: boolean, rule: string): Promise<HandleSettings>;
  /** What a rule gives for an example name and a few members; nothing is saved. */
  previewRule(organizationId: string, rule: string): Promise<HandlePreviewRow[]>;
  /** The before and after of regenerating the chosen people's handles with the saved rule (`null`: everyone whose handle was not set manually). */
  /** The ids of the organisation's members, for choosing whom to regenerate. */
  memberIds(organizationId: string): Promise<string[]>;
  previewRegeneration(organizationId: string, userIds: string[] | null): Promise<HandlePreviewRow[]>;
  regenerate(organizationId: string, userIds: string[] | null): Promise<number>;
  setHandle(organizationId: string, userId: string, handle: string): Promise<string>;
  duplicateGroupNames(organizationId: string): Promise<DuplicateGroupName[]>;
}

/** The live implementation of {@link HandlesApi}. */
export const handlesApi: HandlesApi = {
  settings: (organizationId) => api.get<HandleSettings>(`/api/v1/orgs/${organizationId}/handles/settings`),
  saveSettings: (organizationId, enabled, selfService, rule) =>
    api.put<HandleSettings>(`/api/v1/orgs/${organizationId}/handles/settings`, { enabled, self_service: selfService, rule }),
  previewRule: (organizationId, rule) =>
    api.post<HandlePreviewRow[]>(`/api/v1/orgs/${organizationId}/handles/preview`, { rule }),
  memberIds: async (organizationId) => (await api.get<OrgUser[]>(`/api/v1/orgs/${organizationId}/users`)).map((u) => u.user_id),
  previewRegeneration: (organizationId, userIds) =>
    api.post<HandlePreviewRow[]>(`/api/v1/orgs/${organizationId}/handles/regenerate/preview`, { user_ids: userIds }),
  regenerate: async (organizationId, userIds) =>
    (await api.post<{ changed: number }>(`/api/v1/orgs/${organizationId}/handles/regenerate`, { user_ids: userIds })).changed,
  setHandle: async (organizationId, userId, handle) =>
    (await api.put<{ handle: string }>(`/api/v1/orgs/${organizationId}/users/${userId}/handle`, { handle })).handle,
  duplicateGroupNames: (organizationId) =>
    api.get<DuplicateGroupName[]>(`/api/v1/orgs/${organizationId}/groups/duplicate-names`),
};
