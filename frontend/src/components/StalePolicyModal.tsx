/**
 * Module: components/StalePolicyModal
 *
 * The dialog that sets the inactivity thresholds of one record type (or of every type): the days without activity before
 * a reminder, optionally the days before the automatic abandon, whether the reminder is also posted as a comment and the
 * reason recorded when the record is abandoned.
 *
 * Responsibilities: hold the form values while the dialog is open, check them before sending (a reminder threshold is
 * required and the abandon threshold is later), report a failed save beside the actions and hand the values to `onSave`.
 *
 * Design decisions: the same dialog serves an organisation, a project and a governance profile, so the thresholds read
 * the same everywhere. A record type that cannot be abandoned offers no abandon fields. A row being edited keeps its record
 * type.
 */
import { useState } from "react";

import type { StaleReason, StaleRow, StaleRowInput, StaleType } from "../api/stalePolicy";
import { toErrorMessage } from "../context/ToastContext";
import { useStrings } from "../context/TerminologyContext";
import { FormActions } from "./FormActions";
import { CheckboxField, TextField } from "./FormFields";
import { FormGrid } from "./FormGrid";
import { LabeledSelect } from "./LabeledSelect";
import { Modal } from "./Modal";

/** @param text A days field. @returns Its whole-number value, or `null` when it is empty or not a number. */
function wholeDays(text: string): number | null {
  const trimmed = text.trim();
  if (trimmed === "") return null;
  const value = Number(trimmed);
  return Number.isInteger(value) ? value : Number.NaN;
}

/**
 * @param types The record types a row may be set for.
 * @param reasons The organisation reasons an automatic abandon may name.
 * @param row The row being edited, or `null` to add one.
 * @param taken Record types that already have a row, which an added row cannot repeat.
 * @param onSave Saves the values; rejects to report a failure, which stays in the dialog.
 * @param onClose Closes the dialog.
 */
export function StalePolicyModal({
  types, reasons, row, taken, onSave, onClose,
}: {
  types: StaleType[];
  reasons: StaleReason[];
  row: StaleRow | null;
  taken: string[];
  onSave: (values: StaleRowInput) => Promise<void>;
  onClose: () => void;
}) {
  const strings = useStrings();
  const copy = strings.stalePolicy;
  const available = row ? types : types.filter((t) => !taken.includes(t.artefact_type));
  const [artefactType, setArtefactType] = useState(row?.artefact_type ?? available[0]?.artefact_type ?? "");
  const [remind, setRemind] = useState(row?.remind_after_days?.toString() ?? "");
  const [abandon, setAbandon] = useState(row?.abandon_after_days?.toString() ?? "");
  const [comment, setComment] = useState(row?.post_comment ?? false);
  const [reasonId, setReasonId] = useState(row?.abandon_reason_id ?? "");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const canAbandon = types.find((t) => t.artefact_type === artefactType)?.can_abandon ?? true;

  async function save() {
    const remindDays = wholeDays(remind);
    const abandonDays = canAbandon ? wholeDays(abandon) : null;
    if (artefactType === "" || remindDays === null || Number.isNaN(remindDays) || remindDays < 1) {
      setError(copy.remindInvalid);
      return;
    }
    if (abandonDays !== null && (Number.isNaN(abandonDays) || abandonDays <= remindDays)) {
      setError(copy.abandonInvalid);
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await onSave({
        artefact_type: artefactType, remind_after_days: remindDays, abandon_after_days: abandonDays, post_comment: comment,
        abandon_reason_id: abandonDays !== null && reasonId !== "" ? reasonId : null,
      });
    } catch (err) {
      setError(toErrorMessage(err, copy.saveFailed));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal title={row ? copy.edit : copy.add} onClose={onClose}>
      <div className="stack">
        <FormActions error={error} onCancel={onClose} onSave={() => void save()} saveDisabled={saving} />
        <FormGrid minColumn="16rem">
          <LabeledSelect
            required label={copy.recordType} help={strings.help.staleType} value={artefactType} onChange={setArtefactType}
            placeholder={null} disabled={row !== null} options={available.map((t) => ({ value: t.artefact_type, label: t.label }))}
          />
          <TextField
            required label={copy.remindAfter} help={strings.help.staleRemindAfter} value={remind} onChange={setRemind}
            inputProps={{ type: "number", min: 1, max: 3650, inputMode: "numeric" }}
          />
          {canAbandon && (
            <TextField
              label={copy.abandonAfter} help={strings.help.staleAbandonAfter} value={abandon} onChange={setAbandon}
              inputProps={{ type: "number", min: 2, max: 3650, inputMode: "numeric" }}
            />
          )}
          {canAbandon && abandon.trim() !== "" && (
            <LabeledSelect
              label={copy.reason} help={strings.help.staleReason} value={reasonId} onChange={setReasonId}
              placeholder={copy.reasonDefault} options={reasons.map((r) => ({ value: r.id, label: r.name }))}
            />
          )}
        </FormGrid>
        {!canAbandon && <p className="text-muted">{copy.cannotAbandon}</p>}
        <CheckboxField label={copy.postComment} help={strings.help.stalePostComment} checked={comment} onChange={setComment} />
      </div>
    </Modal>
  );
}
