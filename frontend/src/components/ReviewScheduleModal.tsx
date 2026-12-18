/**
 * Module: components/ReviewScheduleModal
 *
 * Changes one record's review date and reviewer from its page, in a dialog over the shared `ReviewFields`. Saving is the
 * caller's (`RecordReviewChip`): it calls the review endpoint, which does not create a version of the record, and
 * reports a refusal through `error`. Emptying the date and the reviewer removes the schedule.
 */
import { useState } from "react";

import type { RecordReview } from "../api/recordReviews";
import { useStrings } from "../context/TerminologyContext";
import { FormActions } from "./FormActions";
import { Modal } from "./Modal";
import { BLANK_REVIEW, type ReviewDraft } from "../hooks/reviewDraft";
import { ReviewFields } from "./ReviewFields";

/**
 * @param review The record's review as read.
 * @param organizationId The record's organisation.
 * @param projectId The record's project; omit for a record the organisation owns.
 * @param error A save error to show beside the actions.
 * @param onCancel Closes the dialog.
 * @param onSave Called with the values to save.
 */
export function ReviewScheduleModal({
  review, organizationId, projectId, error, onCancel, onSave,
}: {
  review: RecordReview;
  organizationId: string;
  projectId?: string;
  error?: string | null;
  onCancel: () => void;
  onSave: (draft: ReviewDraft) => void;
}) {
  const strings = useStrings().recordReviews;
  const [draft, setDraft] = useState<ReviewDraft>(() => (
    review.review_date || review.reviewer
      ? { date: review.review_date ?? "", reviewer: review.reviewer ? { type: review.reviewer.type, id: review.reviewer.id } : null }
      : BLANK_REVIEW
  ));
  return (
    <Modal title={strings.scheduleTitle} onClose={onCancel}>
      <div className="stack">
        <ReviewFields
          draft={draft} onChange={setDraft} organizationId={organizationId} projectId={projectId}
          display={review.reviewer} intervalDays={review.interval_days}
        />
        <FormActions error={error} onCancel={onCancel} onSave={() => onSave(draft)} />
      </div>
    </Modal>
  );
}
