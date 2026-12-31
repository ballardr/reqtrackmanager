/**
 * Module: api/recordReviews
 *
 * Types and calls for the review date of a record of any type that has one (`ModuleDefinition.review_dates`): when it is
 * next due for review, who reviews it and the review last recorded. One record in a project is
 * `/projects/{id}/artefacts/{type}/{id}/review`; a record the organisation owns and opens at organisation level is
 * `/orgs/{id}/artefacts/{type}/{id}/review`.
 *
 * {@link RecordReviewApi} is injectable so stories stay off the network. A type with no review date in the project reads
 * as `supported: false`, which callers treat as "show nothing".
 */
import { api } from "./client";
import type { Principal, PrincipalRef } from "./types";

/** Where a record lives: a project, or the organisation that owns it. */
export type ReviewScope = { projectId: string; organizationId?: undefined } | { organizationId: string; projectId?: undefined };

/** A record's review and what the caller may do with it. */
export interface RecordReview {
  /** False when the record's type has no review date here; every other field is then empty. */
  supported: boolean;
  /** `YYYY-MM-DD`, the person's own calendar day, or null for none. */
  review_date: string | null;
  reviewer: Principal | null;
  overdue: boolean;
  last_reviewed_at: string | null;
  last_reviewed_by: Principal | null;
  last_review_note: string | null;
  /** The longest gap the review policy allows between reviews, or null for no limit. */
  interval_days: number | null;
  organization_id: string | null;
  can_edit: boolean;
  can_record: boolean;
}

/** What a change of the schedule sends: both values, so a cleared one is sent as null. */
export interface ReviewSchedule {
  review_date: string | null;
  reviewer: PrincipalRef | null;
}

/** What recording a review sends. */
export interface ReviewRecord {
  note: string | null;
  next_review_date: string | null;
}

/** The calls on one record's review; injectable for stories. */
export interface RecordReviewApi {
  get(scope: ReviewScope, type: string, id: string): Promise<RecordReview>;
  /** Makes the record's review date and reviewer exactly these. */
  set(scope: ReviewScope, type: string, id: string, schedule: ReviewSchedule): Promise<RecordReview>;
  /** Records that the record was reviewed and sets the next review date. */
  record(scope: ReviewScope, type: string, id: string, review: ReviewRecord): Promise<RecordReview>;
  /** The record types the project can give a review date, so a page asks about a record only when its type has one. */
  types(projectId: string): Promise<string[]>;
}

function recordBase(scope: ReviewScope, type: string, id: string): string {
  const root = scope.projectId !== undefined ? `/api/v1/projects/${scope.projectId}` : `/api/v1/orgs/${scope.organizationId}`;
  return `${root}/artefacts/${encodeURIComponent(type)}/${id}/review`;
}

/** The live implementation of {@link RecordReviewApi}. */
export const recordReviewApi: RecordReviewApi = {
  get: (scope, type, id) => api.get<RecordReview>(recordBase(scope, type, id)),
  set: (scope, type, id, schedule) => api.put<RecordReview>(recordBase(scope, type, id), schedule),
  record: (scope, type, id, review) => api.post<RecordReview>(`${recordBase(scope, type, id)}/record`, review),
  types: async (projectId) => (await api.get<{ types: string[] }>(`/api/v1/projects/${projectId}/review-types`)).types,
};

const typeReads = new WeakMap<RecordReviewApi, Map<string, Promise<string[]>>>();

/**
 * The record types a project can give a review date, read once per project and api and shared by every caller on the
 * page, so a page of many records asks once.
 *
 * @param reviewApi The calls.
 * @param projectId The project.
 * @returns The registered artefact type keys; empty when the read failed (a failed read is retried by the next caller).
 */
export function reviewTypes(reviewApi: RecordReviewApi, projectId: string): Promise<string[]> {
  let byProject = typeReads.get(reviewApi);
  if (!byProject) {
    byProject = new Map();
    typeReads.set(reviewApi, byProject);
  }
  let read = byProject.get(projectId);
  if (!read) {
    read = reviewApi.types(projectId).catch(() => {
      byProject?.delete(projectId);
      return [];
    });
    byProject.set(projectId, read);
  }
  return read;
}
