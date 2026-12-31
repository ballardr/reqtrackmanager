/**
 * Module: components/RecordReviewModal
 *
 * Records that a person reviewed a record: what was found and when the next review is due. Saving is the caller's
 * (`RecordReviewChip`), which calls the review endpoint; a refusal (a date that is not in the future, one beyond the review
 * policy's interval) comes back through `error`. When the review policy sets an interval the next date starts at the
 * longest gap it allows, so a review is recorded in one step.
 */
import { useState } from "react";

import type { ReviewRecord } from "../api/recordReviews";
import { useStrings } from "../context/TerminologyContext";
import { localToday } from "../utils/localDate";
import { DateField, TextField } from "./FormFields";
import { FormActions } from "./FormActions";
import { FormGrid } from "./FormGrid";
import { Modal } from "./Modal";

/** The longest note the server stores. */
const NOTE_LIMIT = 500;

/** `day` (`YYYY-MM-DD`) moved by `days` calendar days, built from its parts so no timezone shifts it. */
function plusDays(day: string, days: number): string {
  const [year, month, date] = day.split("-").map(Number);
  const moved = new Date(year, month - 1, date + days);
  return localToday(moved);
}

/**
 * @param intervalDays The review policy's longest gap in days, or null for no limit.
 * @param error A save error to show beside the actions.
 * @param onCancel Closes the dialog.
 * @param onSave Called with the note and the next review date (null for none).
 */
export function RecordReviewModal({
  intervalDays, error, onCancel, onSave,
}: {
  intervalDays: number | null;
  error?: string | null;
  onCancel: () => void;
  onSave: (review: ReviewRecord) => void;
}) {
  const allStrings = useStrings();
  const strings = allStrings.recordReviews;
  const [note, setNote] = useState("");
  const [next, setNext] = useState(() => (intervalDays !== null ? plusDays(localToday(), intervalDays) : ""));
  return (
    <Modal title={strings.recordTitle} onClose={onCancel}>
      <div className="stack">
        <FormGrid minColumn="14rem">
          <TextField
            label={strings.note} value={note} onChange={setNote} help={allStrings.help.recordReviewNote}
            inputProps={{ maxLength: NOTE_LIMIT }}
          />
          <DateField
            label={strings.nextReviewDate} value={next} onChange={setNext} help={allStrings.help.recordNextReviewDate}
            hint={intervalDays !== null ? strings.intervalHint(intervalDays) : undefined}
          />
        </FormGrid>
        <FormActions
          error={error} onCancel={onCancel} saveLabel={strings.recordLabel}
          onSave={() => onSave({ note: note.trim() || null, next_review_date: next || null })}
        />
      </div>
    </Modal>
  );
}
