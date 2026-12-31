/**
 * Fixtures for the review date stories: a record's review and a fake `RecordReviewApi` whose methods are `fn()` spies,
 * so a story can assert what was called without a network.
 */
import { fn } from "storybook/test";

import type { RecordReview, RecordReviewApi, ReviewRecord, ReviewSchedule } from "../api/recordReviews";

export const REVIEW_PROJECT_ID = "project-1";
export const REVIEW_ORGANIZATION_ID = "org-1";

/** `YYYY-MM-DD` of the day `days` from today (negative for the past), in the person's own day. */
export function reviewDay(days: number): string {
  const day = new Date();
  day.setDate(day.getDate() + days);
  return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
}

/** A record's review: due in thirty days, the caller may change and record it. */
export function buildReview(overrides: Partial<RecordReview> = {}): RecordReview {
  return {
    supported: true, review_date: reviewDay(30), reviewer: null, overdue: false, last_reviewed_at: null,
    last_reviewed_by: null, last_review_note: null, interval_days: null, organization_id: REVIEW_ORGANIZATION_ID,
    can_edit: true, can_record: true, ...overrides,
  };
}

/** A fake `RecordReviewApi`; the writes answer with a review that reflects the change. */
export function buildReviewApi(
  data: RecordReview = buildReview(), overrides: Partial<RecordReviewApi> = {}, types: string[] = ["decision"],
): RecordReviewApi {
  return {
    get: fn(async () => data),
    set: fn(async (_scope, _type, _id, schedule: ReviewSchedule) => ({
      ...data, review_date: schedule.review_date, overdue: false,
    })),
    record: fn(async (_scope, _type, _id, review: ReviewRecord) => ({
      ...data, review_date: review.next_review_date, last_review_note: review.note, last_reviewed_at: `${reviewDay(0)}T09:00:00Z`,
      overdue: false,
    })),
    types: fn(async () => types),
    ...overrides,
  };
}
