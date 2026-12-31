/**
 * Module: components/RecordReviewChip
 *
 * A record's review in its header row: a chip "Review due {date}" (with an Overdue badge once the date has passed) for a
 * record that has a review date, or an "Add review date" button for someone who may set one. The chip's own buttons
 * record a review and change the schedule, each only for someone who may.
 *
 * - `RecordReviewChip` draws a review that `useRecordReview` has read; it draws nothing for a type without a review date,
 *   a failed read, or a record with no date that the viewer cannot add one to (`reviewShown`, so `RecordTags` can keep its
 *   empty row out of the page).
 * - Changing the schedule and recording a review open `ReviewScheduleModal` and `RecordReviewModal`; a refusal is shown
 *   in the dialog, a save ends in a toast (`useRecordReview`). Emptying the date and the reviewer removes the schedule.
 * - `RecordReviewControl` reads and draws in one step, for a page that has no `RecordTags` (an organisation page of a
 *   record the organisation owns).
 *
 * `api` is injectable for stories; `onChanged` lets a page refresh anything showing the change (the Activity tab).
 */
import { CalendarClock, CheckCheck, Pencil, Plus } from "lucide-react";
import { useState } from "react";

import { recordReviewApi, type RecordReviewApi, type ReviewScope } from "../api/recordReviews";
import { useStrings } from "../context/TerminologyContext";
import { reviewShown } from "../hooks/reviewDraft";
import { useRecordReview } from "../hooks/useRecordReview";
import { formatPlainDate } from "../utils/localDate";
import { Badge } from "./Badge";
import { RecordReviewModal } from "./RecordReviewModal";
import { ReviewScheduleModal } from "./ReviewScheduleModal";
import { Tooltip } from "./Tooltip";

/**
 * Reads and draws a record's review.
 *
 * @param scope The record's project, or the organisation that owns it.
 * @param artefactType The record's registered artefact type.
 * @param artefactId The record's id.
 * @param api The review calls (the live ones by default).
 * @param onChanged Called after a change was saved.
 */
export function RecordReviewControl({
  scope, artefactType, artefactId, api = recordReviewApi, onChanged,
}: { scope: ReviewScope; artefactType: string; artefactId: string; api?: RecordReviewApi; onChanged?: () => void }) {
  const review = useRecordReview(scope, artefactType, artefactId, api, onChanged);
  return <RecordReviewChip review={review} scope={scope} />;
}

/**
 * @param review What `useRecordReview` returned for the record.
 * @param scope The record's project, or the organisation that owns it.
 */
export function RecordReviewChip({
  review, scope,
}: { review: ReturnType<typeof useRecordReview>; scope: ReviewScope }) {
  const strings = useStrings();
  const text = strings.recordReviews;
  const [dialog, setDialog] = useState<"schedule" | "record" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const data = review.data;
  if (!reviewShown(data)) return null;
  const organizationId = data.organization_id ?? scope.organizationId;
  if (!organizationId) return null;

  const open = (which: "schedule" | "record") => {
    setError(null);
    setDialog(which);
  };
  async function run(action: () => Promise<void>, failed: (message: string) => string) {
    setError(null);
    try {
      await action();
      setDialog(null);
    } catch (err) {
      setError(failed(err instanceof Error ? err.message : strings.common.error));
    }
  }

  const last = data.last_reviewed_at
    ? [
      text.lastReview(formatPlainDate(data.last_reviewed_at.slice(0, 10)), data.last_reviewed_by?.label ?? null),
      data.last_review_note ? text.lastNote(data.last_review_note) : null,
    ].filter(Boolean).join("\n")
    : null;
  const label = data.review_date ? text.chipLabel(formatPlainDate(data.review_date)) : text.noDate;
  return (
    <>
      {data.review_date || data.reviewer ? (
        <Tooltip label={last ? `${text.kind}\n${last}` : text.kind}>
          <span className="chip">
            <CalendarClock size={12} aria-hidden="true" style={{ flex: "none" }} />
            <span className="chip__label">{label}</span>
            {data.overdue && <Badge tone="warning">{text.overdue}</Badge>}
            {data.can_record && (
              <Tooltip label={text.recordLabel}>
                <button type="button" className="chip__remove" aria-label={text.recordLabel} onClick={() => open("record")}>
                  <CheckCheck size={12} />
                </button>
              </Tooltip>
            )}
            {data.can_edit && (
              <Tooltip label={text.editLabel}>
                <button type="button" className="chip__remove" aria-label={text.editLabel} onClick={() => open("schedule")}>
                  <Pencil size={12} />
                </button>
              </Tooltip>
            )}
          </span>
        </Tooltip>
      ) : (
        <button type="button" className="btn btn-sm" onClick={() => open("schedule")}>
          <Plus size={14} aria-hidden="true" /> {text.addLabel}
        </button>
      )}
      {dialog === "schedule" && (
        <ReviewScheduleModal
          review={data} organizationId={organizationId} projectId={scope.projectId} error={error} onCancel={() => setDialog(null)}
          onSave={(draft) => void run(
            () => review.save({ review_date: draft.date || null, reviewer: draft.reviewer }), text.saveFailed,
          )}
        />
      )}
      {dialog === "record" && (
        <RecordReviewModal
          intervalDays={data.interval_days} error={error} onCancel={() => setDialog(null)}
          onSave={(recorded) => void run(() => review.record(recorded), text.recordFailed)}
        />
      )}
    </>
  );
}
