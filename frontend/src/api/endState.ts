/**
 * Module: api/endState
 *
 * Types and calls for the standard end-state moves of a record (`routers/withdrawal.py`): reading where a record stands
 * (`end-state`), and Withdraw, Archive, Reinstate, Restart and Reopen, for a record a project owns and for one the
 * organisation owns. A record type is addressed only by its registered type string; nothing here knows a particular type.
 *
 * Responsibilities:
 * - `EndStateApi`: the injectable calls (stories pass a fake), and `endStateApi`, the live implementation.
 * - `WITHDRAWAL_REASON_KIND_LABEL`: the label of each reason kind, for the Withdraw dialog and the record's outcome line.
 *
 * Design decisions: the server decides what the caller may do (`can_*` flags), so no screen repeats a permission or a
 * state rule; a successor is sent as a type and an id, as the server stores it.
 */
import { api } from "./client";

/** The kinds a withdrawal reason has; the organisation names its own reasons over these. */
export type WithdrawalReasonKind = "superseded" | "retired" | "archived" | "revoked";

export const WITHDRAWAL_REASON_KIND_LABEL: Record<WithdrawalReasonKind, string> = {
  superseded: "Superseded",
  retired: "Retired",
  archived: "Archived",
  revoked: "Revoked",
};

/** The kind a state carries in its type's lifecycle (`LifecycleDefinition.state_kinds`), or null for a working state. */
export type StateKind = "approved" | "completed" | "withdrawn" | "cancelled" | "rejected";

export const STATE_KIND_LABEL: Record<StateKind, string> = {
  approved: "Approved",
  completed: "Completed",
  withdrawn: "Withdrawn",
  cancelled: "Cancelled",
  rejected: "Rejected",
};

/** The overlay on a record that left force: why, who, and whether it can still be reinstated. */
export interface RecordOutcome {
  end_kind: StateKind;
  reason_kind: WithdrawalReasonKind | null;
  reason_name: string | null;
  note: string | null;
  successor_type: string | null;
  successor_id: string | null;
  previous_state: string | null;
  acted_by: string | null;
  withdrawn_at: string;
  window_days: number | null;
  window_source: string;
  reinstate_until: string | null;
  can_reinstate: boolean;
}

/** Where a record stands and which end-state moves the caller may make now. */
export interface EndState {
  state: string;
  kind: StateKind | null;
  outcome: RecordOutcome | null;
  can_withdraw: boolean;
  can_reinstate: boolean;
  can_restart: boolean;
  reopen_to: string[];
  /** Links of this record that point to a record that left force and wait for a person (`services/link_review.py`). */
  links_to_review: number;
}

/** One reason of a project's effective list. */
export interface WithdrawalReasonRow {
  id: string;
  name: string;
  display_order: number;
  is_enabled: boolean;
  source: "org" | "project_override" | "project_local";
  kind: WithdrawalReasonKind | null;
}

/** What Withdraw sends. */
export interface WithdrawRequest {
  reason_id: string;
  note?: string;
  successor_type?: string;
  successor_id?: string;
}

/** The record an end-state move applies to: a project's, or one the organisation owns. */
export interface EndStateOwner {
  projectId?: string;
  organizationId?: string;
}

/** The calls the end-state controls make. */
export interface EndStateApi {
  get(owner: EndStateOwner, type: string, id: string): Promise<EndState>;
  withdraw(owner: EndStateOwner, type: string, id: string, request: WithdrawRequest): Promise<EndState>;
  archive(owner: EndStateOwner, type: string, id: string, note?: string): Promise<EndState>;
  reinstate(owner: EndStateOwner, type: string, id: string, comment: string): Promise<EndState>;
  restart(owner: EndStateOwner, type: string, id: string, comment?: string): Promise<EndState>;
  reopen(owner: EndStateOwner, type: string, id: string, to?: string, comment?: string): Promise<EndState>;
  /** The reasons a project offers: the organisation's list with the project's own changes. */
  reasons(projectId: string): Promise<WithdrawalReasonRow[]>;
}

/** The address of a record's end-state routes. */
function base(owner: EndStateOwner, type: string, id: string): string {
  const root = owner.projectId ? `/api/v1/projects/${owner.projectId}` : `/api/v1/orgs/${owner.organizationId}`;
  return `${root}/artefacts/${encodeURIComponent(type)}/${id}`;
}

/** The live implementation of {@link EndStateApi}. */
export const endStateApi: EndStateApi = {
  get: (owner, type, id) => api.get<EndState>(`${base(owner, type, id)}/end-state`),
  withdraw: (owner, type, id, request) => api.post<EndState>(`${base(owner, type, id)}/withdraw`, request),
  archive: (owner, type, id, note) => api.post<EndState>(`${base(owner, type, id)}/archive`, { note: note || null }),
  reinstate: (owner, type, id, comment) => api.post<EndState>(`${base(owner, type, id)}/reinstate`, { comment }),
  restart: (owner, type, id, comment) => api.post<EndState>(`${base(owner, type, id)}/restart`, { comment: comment || null }),
  reopen: (owner, type, id, to, comment) =>
    api.post<EndState>(`${base(owner, type, id)}/reopen`, { to: to ?? null, comment: comment || null }),
  reasons: (projectId) => api.get<WithdrawalReasonRow[]>(`/api/v1/projects/${projectId}/withdrawal-reasons`),
};
