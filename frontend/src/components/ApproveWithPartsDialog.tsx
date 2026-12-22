/**
 * Module: components/ApproveWithPartsDialog
 *
 * The one confirmation shown when approving a record that is made of parts (a diagram and its elements and connections):
 * the parts that would be approved with it, each with the state it moves to, and a choice between approving all of them
 * and approving the record only (docs/ux-style-guide.md, "Pattern: approving a record with its parts").
 *
 * Responsibilities:
 * - List the parts with `ApprovalPartsList` and say that the action is all or nothing.
 * - Offer "Approve with N parts" (unavailable while a part cannot be moved by the caller, with the reason on that part) and
 *   "Approve ... only"; keep the dialog open with the server's refusal when the action fails.
 *
 * Design decisions: the dialog holds no rule; which parts exist, their targets and whether the caller may move them come
 * from the server (`api/lifecycleParts`). The two actions sit in the dialog header (`FormActions`), as in every form.
 *
 * Dependencies: `Modal`, `FormActions`, `LifecyclePartsList`.
 */
import { useState } from "react";

import type { LifecyclePart } from "../api/lifecycleParts";
import { t } from "../i18n/strings";
import { FormActions } from "./FormActions";
import { ApprovalPartsList } from "./LifecyclePartsList";
import { Modal } from "./Modal";

const strings = t();

/**
 * @param recordLabel The record's singular name ("Diagram").
 * @param parts The parts that would be approved with it, in the order they move.
 * @param onApprove Approves the record, with its parts when `cascade`; resolves to the refusal text, or null when it was made.
 * @param onClose Closes the dialog.
 */
export function ApproveWithPartsDialog({
  recordLabel, parts, onApprove, onClose,
}: {
  recordLabel: string;
  parts: LifecyclePart[];
  onApprove: (cascade: boolean) => Promise<string | null>;
  onClose: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const blocked = parts.some((part) => part.blocked !== null);

  async function approve(cascade: boolean) {
    if (busy) return;
    setBusy(true);
    setError(null);
    const refusal = await onApprove(cascade);
    setBusy(false);
    if (refusal === null) onClose();
    else setError(refusal);
  }

  return (
    <Modal title={strings.lifecycleParts.approveTitle(recordLabel)} onClose={onClose}>
      <div className="stack">
        <p style={{ margin: 0 }}>{strings.lifecycleParts.approveIntro(recordLabel, parts.length)}</p>
        {blocked && <p role="status" style={{ margin: 0 }}>{strings.lifecycleParts.blockedIntro}</p>}
        <ApprovalPartsList parts={parts} />
        <FormActions
          onCancel={onClose} onSave={() => void approve(true)} saveLabel={strings.lifecycleParts.approveWithParts(parts.length)}
          saveDisabled={busy || blocked} error={error}
        >
          <button type="button" className="btn" disabled={busy} onClick={() => void approve(false)}>
            {strings.lifecycleParts.approveOnly(recordLabel)}
          </button>
        </FormActions>
      </div>
    </Modal>
  );
}
