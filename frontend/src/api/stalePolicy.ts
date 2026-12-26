/**
 * Module: api/stalePolicy
 *
 * Types and calls for the stale record policy of an organisation and of a project (`/orgs/{id}/stale-policy`,
 * `/projects/{id}/stale-policy`): the threshold rows and the thresholds in force with the source of each. A governance profile's rows arrive inside its lifecycle policy, so its adapter
 * (`modules/traceability/api`) maps them into {@link StalePolicy}.
 *
 * {@link StalePolicyApi} is the shape the shared panel takes, so a story stays off the network and a profile supplies its own calls.
 */
import { api } from "./client";

/** One stored threshold row of a tier. */
export interface StaleRow {
  /** A registered record type, or `*` for every type. */
  artefact_type: string;
  remind_after_days: number | null;
  abandon_after_days: number | null;
  post_comment: boolean;
  abandon_reason_id: string | null;
}

/** The thresholds in force for one record type and where each came from. */
export interface StaleEffective {
  artefact_type: string;
  label: string;
  remind_after_days: number | null;
  abandon_after_days: number | null;
  post_comment: boolean;
  /** `profile`, `project` or `organization`. */
  remind_source: string | null;
  abandon_source: string | null;
  profile_names: string[];
  /** Whether some source gives the type thresholds of its own. */
  specific: boolean;
}

/** A record type a row may be set for. */
export interface StaleType {
  artefact_type: string;
  label: string;
  can_abandon: boolean;
}

/** An organisation reason an automatic abandon may name. */
export interface StaleReason {
  id: string;
  name: string;
}

/** A tier's rows and what the form needs to edit them. */
export interface StalePolicy {
  rows: StaleRow[];
  /** What is in force for each type; empty for a tier that does not resolve it (a governance profile). */
  effective: StaleEffective[];
  types: StaleType[];
  reasons: StaleReason[];
}

/** The values a row is set from. */
export interface StaleRowInput {
  artefact_type: string;
  remind_after_days: number;
  abandon_after_days: number | null;
  post_comment: boolean;
  abandon_reason_id: string | null;
}

/** The calls of one tier. */
export interface StalePolicyApi {
  get: () => Promise<StalePolicy>;
  set: (row: StaleRowInput) => Promise<StalePolicy>;
  remove: (artefactType: string) => Promise<StalePolicy>;
}

/** @param base `/api/v1/orgs/{id}` or `/api/v1/projects/{id}`. @returns The calls of that tier. */
function tierApi(base: string): StalePolicyApi {
  const url = `${base}/stale-policy`;
  return {
    get: () => api.get<StalePolicy>(url),
    set: (row) => api.post<StalePolicy>(url, row),
    remove: (artefactType) => api.delete<StalePolicy>(`${url}/${encodeURIComponent(artefactType)}`),
  };
}

export const stalePolicyApi = {
  org: (organizationId: string) => tierApi(`/api/v1/orgs/${organizationId}`),
  project: (projectId: string) => tierApi(`/api/v1/projects/${projectId}`),
};
