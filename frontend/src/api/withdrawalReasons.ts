/**
 * Module: api/withdrawalReasons
 *
 * The withdrawal reasons (`routers/withdrawal.py`) at both tiers in the shapes the shared `TypeVocabularyPanels` take,
 * and the reinstate window at both tiers. A reason has a name and a kind (`superseded`, `retired`, `archived` or
 * `revoked`) that carries the behaviour; the panels carry the kind as their extra text field.
 *
 * The reinstate window is the number of days after a withdrawal in which Reinstate is offered: `0` never, `null` no limit.
 */
import type { OrgTypeRow, OrgTypeVocabularyApi, ProjectTypeVocabularyApi } from "../components/TypeVocabularyPanels";
import { api } from "./client";
import { orgVocabularyApi, projectVocabularyApi } from "./typeVocabulary";

const baseOrg = orgVocabularyApi((organizationId) => `/api/v1/orgs/${organizationId}/withdrawal-reasons`);
const baseProject = projectVocabularyApi((projectId) => `/api/v1/projects/${projectId}/withdrawal-reasons`);

const orgApi: OrgTypeVocabularyApi<OrgTypeRow> = {
  ...baseOrg,
  create: (organizationId, name, kind) =>
    api.post<OrgTypeRow>(`/api/v1/orgs/${organizationId}/withdrawal-reasons`, { name, kind: (kind ?? "").trim().toLowerCase() }),
  update: (organizationId, typeId, { kind, ...values }) =>
    api.patch<OrgTypeRow>(`/api/v1/orgs/${organizationId}/withdrawal-reasons/${typeId}`, {
      ...values, ...(kind ? { kind: kind.trim().toLowerCase() } : {}),
    }),
};

const projectApi: ProjectTypeVocabularyApi = {
  ...baseProject,
  createLocal: (projectId, name, displayOrder, kind) =>
    api.post<unknown>(`/api/v1/projects/${projectId}/withdrawal-reasons`, {
      name, display_order: displayOrder ?? null, kind: (kind ?? "").trim().toLowerCase(),
    }),
  override: (projectId, typeRefId, values) =>
    api.put<unknown>(`/api/v1/projects/${projectId}/withdrawal-reasons/${typeRefId}`, {
      name: values.name, display_order: values.display_order, is_enabled: values.is_enabled,
    }),
};

export const withdrawalReasonApi = { project: projectApi, org: orgApi };

/** A tier's own reinstate window and the one in force (`GET .../reinstate-window`). */
export interface ReinstateWindow {
  has_setting: boolean;
  days: number | null;
  effective_days: number | null;
  effective_source: string;
}

/** @param base `/api/v1/orgs/{id}` or `/api/v1/projects/{id}`. @returns The calls of that tier's window. */
function windowApi(base: string) {
  const url = `${base}/reinstate-window`;
  return {
    get: () => api.get<ReinstateWindow>(url),
    set: (days: number | null) => api.put<ReinstateWindow>(url, { days }),
    clear: () => api.delete<ReinstateWindow>(url),
  };
}

export const reinstateWindowApi = {
  org: (organizationId: string) => windowApi(`/api/v1/orgs/${organizationId}`),
  project: (projectId: string) => windowApi(`/api/v1/projects/${projectId}`),
};
