/**
 * Module: hooks/reviewDraft
 *
 * The values a review date form edits (`ReviewFields`) and the draft with nothing set, shared by the create form's
 * `ReviewField` and the schedule dialog, with `reviewShown` (whether a read review has anything to draw).
 */
import type { RecordReview } from "../api/recordReviews";
import type { PrincipalRef } from "../api/types";

/** The review date and reviewer being edited. */
export interface ReviewDraft {
  /** `YYYY-MM-DD`, or "" for none. */
  date: string;
  reviewer: PrincipalRef | null;
}

/** A draft with nothing set. */
export const BLANK_REVIEW: ReviewDraft = { date: "", reviewer: null };

/**
 * Whether a read review has anything to draw: a date or reviewer, or a viewer who may add them.
 *
 * @param data The review `useRecordReview` read, or null while unread or unavailable.
 * @returns True when the chip should be drawn.
 */
export function reviewShown(data: RecordReview | null): data is RecordReview {
  return !!data && !!(data.review_date || data.reviewer || data.can_edit);
}
