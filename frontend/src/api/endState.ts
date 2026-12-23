/**
 * Module: api/endState
 *
 * Types and calls for the standard end-state moves of a record (`routers/withdrawal.py`): reading where a record stands
 * (`end-state`), and Withdraw, Abandon, Reinstate, Restart and Reopen, for a record a project owns and for one the
 * organisation owns. A record type is addressed only by its registered type string; nothing here knows a particular type.
 *
 * Responsibilities:
 * - `EndStateApi`: the injectable calls (stories pass a fake), and `endStateApi`, the live implementation.
 * - `END_REASON_KIND_LABEL`: the label of each reason kind, for the Withdraw dialog and the record's outcome line.
 *
 * Design decisions: the server decides what the caller may do (`can_*` flags), so no screen repeats a permission or a
 * state rule; a successor is sent as a type and an id, as the server stores it. A move that can make a link (a
 * successor's Supersedes link, a restart's copy) tells the relation views to read again.
 */
import { api } from "./client";
import { lifecyclePartsApi, type LifecyclePart, type PartRef } from "./lifecycleParts";
import { notifyRecordRelationsChanged } from "./recordChanges";

/** The kinds an end reason has; the organisation names its own reasons over these. */
export type EndReasonKind = "superseded" | "retired" | "revoked" | "not_needed" | "replaced" | "inactive" | "other";

/** How a record ended: Withdrawn (it was in force) or Abandoned (it never was). */
export type EndKind = "withdrawn" | "abandoned";

export const END_REASON_KIND_LABEL: Record<EndReasonKind, string> = {
  superseded: "Superseded",
  retired: "Retired",
  revoked: "Revoked",
  not_needed: "Not needed",
  replaced: "Replaced",
  inactive: "Inactive",
  other: "Other",
};

/** The reason kinds that offer a successor record. */
export const SUCCESSOR_REASON_KINDS: readonly EndReasonKind[] = ["superseded", "replaced"];

/** The kind a state carries in its type's lifecycle (`LifecycleDefinition.state_kinds`), or null for a working state. */
export type StateKind = "draft" | "under_review" | "approved" | "completed" | "withdrawn" | "abandoned" | "rejected";

export const STATE_KIND_LABEL: Record<StateKind, string> = {
  draft: "Draft",
  under_review: "Under review",
  approved: "Approved",
  completed: "Completed",
  withdrawn: "Withdrawn",
  abandoned: "Abandoned",
  rejected: "Rejected",
};

/** The overlay on a record that left force: why, who, and whether it can still be reinstated. */
export interface RecordOutcome {
  end_kind: StateKind;
  reason_kind: EndReasonKind | null;
  reason_name: string | null;
  note: string | null;
  successor_type: string | null;
  successor_id: string | null;
  /** The successor's code and title, when the owner's project can see it. */
  successor_label?: string | null;
  previous_state: string | null;
  acted_by: string | null;
  withdrawn_at: string;
  window_days: number | null;
  window_source: string;
  reinstate_until: string | null;
  can_reinstate: boolean;
}

/** The record a Restart made, with how many of the old record's links it carries. */
export interface RestartedAs {
  id: string;
  code: string;
  links_copied: number;
  links_skipped: number;
}

/** A record's standing under the stale policy (`services/record_staleness.py`): present only while a policy applies to it. */
export interface StaleState {
  last_activity_at: string;
  idle_days: number;
  remind_after_days: number;
  abandon_after_days: number | null;
  remind_at: string;
  abandon_at: string | null;
  /** When the reminder for this period of inactivity was sent. */
  reminded_at: string | null;
  remind_source: string | null;
  abandon_source: string | null;
  /** The reminder threshold has passed. */
  reminder_due: boolean;
  /** The caller may confirm the record is still needed. */
  can_confirm: boolean;
}

/** Where a record stands and which end-state moves the caller may make now. */
export interface EndState {
  state: string;
  kind: StateKind | null;
  outcome: RecordOutcome | null;
  can_withdraw: boolean;
  can_abandon: boolean;
  can_reinstate: boolean;
  can_restart: boolean;
  reopen_to: string[];
  /** The new record a Restart of a Withdrawn record made, set on the response to that Restart. */
  restarted_as?: RestartedAs | null;
  /** Links of this record that point to a record that left force and wait for a person (`services/link_review.py`). */
  links_to_review: number;
  /** True when the record's type has parts that move with it (`api/lifecycleParts`). */
  has_parts: boolean;
  /** Where the record stands under the stale policy, or null when no policy applies. */
  stale?: StaleState | null;
}

/** One reason of a project's effective list. */
export interface EndReasonRow {
  id: string;
  name: string;
  display_order: number;
  is_enabled: boolean;
  source: "org" | "project_override" | "project_local";
  kind: EndReasonKind | null;
  /** The end kind the reason serves, or null when it serves both (Other). */
  end_kind: EndKind | null;
}

/** What Withdraw and Abandon send. */
export interface WithdrawRequest {
  reason_id: string;
  note?: string;
  successor_type?: string;
  successor_id?: string;
  /** Parts withdrawn with the record, with its reason and note (`api/lifecycleParts`). */
  parts?: PartRef[];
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
  abandon(owner: EndStateOwner, type: string, id: string, request: WithdrawRequest): Promise<EndState>;
  reinstate(owner: EndStateOwner, type: string, id: string, comment: string): Promise<EndState>;
  restart(owner: EndStateOwner, type: string, id: string, comment?: string): Promise<EndState>;
  reopen(owner: EndStateOwner, type: string, id: string, to?: string, comment?: string): Promise<EndState>;
  /** Records that the record is still needed, which counts as activity. */
  stillNeeded(owner: EndStateOwner, type: string, id: string): Promise<void>;
  /** The reasons a project offers: the organisation's list with the project's own changes. */
  reasons(projectId: string): Promise<EndReasonRow[]>;
  /** The parts a withdrawal can take with the record (a project's record whose type has parts); stories without parts omit it. */
  parts?(projectId: string, type: string, id: string): Promise<LifecyclePart[]>;
}

/** The address of a record's end-state routes. */
function base(owner: EndStateOwner, type: string, id: string): string {
  const root = owner.projectId ? `/api/v1/projects/${owner.projectId}` : `/api/v1/orgs/${owner.organizationId}`;
  return `${root}/artefacts/${encodeURIComponent(type)}/${id}`;
}

/** Passes a move's result on and tells the relation views to read again, since the move may have made a link. */
async function linking(move: Promise<EndState>): Promise<EndState> {
  const state = await move;
  notifyRecordRelationsChanged();
  return state;
}

/** The live implementation of {@link EndStateApi}. */
export const endStateApi: EndStateApi = {
  get: (owner, type, id) => api.get<EndState>(`${base(owner, type, id)}/end-state`),
  withdraw: (owner, type, id, request) => linking(api.post<EndState>(`${base(owner, type, id)}/withdraw`, request)),
  abandon: (owner, type, id, request) => linking(api.post<EndState>(`${base(owner, type, id)}/abandon`, request)),
  reinstate: (owner, type, id, comment) => api.post<EndState>(`${base(owner, type, id)}/reinstate`, { comment }),
  restart: (owner, type, id, comment) =>
    linking(api.post<EndState>(`${base(owner, type, id)}/restart`, { comment: comment || null })),
  reopen: (owner, type, id, to, comment) =>
    api.post<EndState>(`${base(owner, type, id)}/reopen`, { to: to ?? null, comment: comment || null }),
  stillNeeded: (owner, type, id) => api.post<void>(`${base(owner, type, id)}/still-needed`, {}),
  reasons: (projectId) => api.get<EndReasonRow[]>(`/api/v1/projects/${projectId}/end-reasons`),
  parts: (projectId, type, id) => lifecyclePartsApi.get(projectId, type, id, "withdraw"),
};
