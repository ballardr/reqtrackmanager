/**
 * Module: modules/traceability/ExceptionReviewModal
 *
 * Records a periodic review of a traceability exception: the findings and when it is next to be reviewed. A review does
 * not change the exception's status or cover.
 *
 * Dependencies: shared form fields, `FormActions`.
 */
import { useState } from "react";

import { FormActions } from "../../components/FormActions";
import { DateField, TextAreaField } from "../../components/FormFields";
import { Modal } from "../../components/Modal";
import { toErrorMessage } from "../../context/ToastContext";
import { localToday } from "../../utils/localDate";
import { EXCEPTION_HELP } from "./help";

/**
 * @param current The review date now set, offered as the starting value when it is in the future.
 * @param onSave Records the review; a rejection keeps the dialog open with its message.
 * @param onClose Closes the dialog.
 */
export function ExceptionReviewModal({
  current, onSave, onClose,
}: { current: string | null; onSave: (nextReviewDate: string | null, notes: string) => Promise<void>; onClose: () => void }) {
  const [next, setNext] = useState(current && current > localToday() ? current : "");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await onSave(next || null, notes.trim());
      onClose();
    } catch (err) {
      setError(toErrorMessage(err, "The review could not be recorded."));
      setBusy(false);
    }
  }

  return (
    <Modal title="Record a review" onClose={onClose}>
      <div className="stack">
        <TextAreaField markdown="simple" helpNotNeeded label="Findings" value={notes} onChange={setNotes} />
        <DateField label="Next review date" help={EXCEPTION_HELP.nextReview} value={next} onChange={setNext} inputProps={{ min: localToday() }} />
        <FormActions error={error} onCancel={onClose} onSave={() => void save()} saveLabel="Record review" saveDisabled={busy} cancelDisabled={busy} />
      </div>
    </Modal>
  );
}
