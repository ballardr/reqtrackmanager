/**
 * Module: components/RecordCopyModal
 *
 * The dialog behind a record's Copy row for a type whose copy can be pointed at another record (a change request's
 * requirement, an exception's record): one field for the code of that record, empty to keep the original's
 * (docs/ux-style-guide.md, "Pattern: copy a record").
 *
 * Responsibilities: collect the target code; hand it to `onCopy`, closing only when the copy was made (a refusal is
 * already reported by the caller, and the dialog keeps what was typed).
 */
import { useState } from "react";

import { t } from "../i18n/strings";
import { FormActions } from "./FormActions";
import { TextField } from "./FormFields";
import { Modal } from "./Modal";

const strings = t();

/**
 * @param recordLabel The record's singular name ("Change request").
 * @param targetLabel The label of the column the copy can be pointed through ("Requirement").
 * @param onCopy Makes the copy with the typed code (empty for none); resolves true when it exists, which closes the dialog.
 * @param onClose Closes the dialog.
 */
export function RecordCopyModal({
  recordLabel, targetLabel, onCopy, onClose,
}: {
  recordLabel: string;
  targetLabel: string;
  onCopy: (target: string) => Promise<boolean>;
  onClose: () => void;
}) {
  const [target, setTarget] = useState("");
  const [busy, setBusy] = useState(false);

  async function copy() {
    if (busy) return;
    setBusy(true);
    const made = await onCopy(target.trim());
    setBusy(false);
    if (made) onClose();
  }

  return (
    <Modal title={strings.recordCopy.title(recordLabel)} onClose={onClose}>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); void copy(); }}>
        <TextField
          label={targetLabel} value={target} onChange={setTarget} help={strings.help.recordCopyTarget}
          inputProps={{ autoFocus: true }}
        />
        <FormActions onCancel={onClose} onSave={() => void copy()} saveLabel={strings.recordCopy.label} saveDisabled={busy} />
      </form>
    </Modal>
  );
}
