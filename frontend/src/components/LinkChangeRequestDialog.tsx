/**
 * Module: components/LinkChangeRequestDialog
 *
 * The dialog of **Request removal** and **Request confirmation** on a link row: the one required reason (at most
 * 500 characters, as the server accepts) that is sent to the people who hold the Link permission, with `FormActions` in
 * the dialog header. It sends nothing itself; the caller makes the request.
 */
import { useState } from "react";

import { useStrings } from "../context/TerminologyContext";
import { FormActions } from "./FormActions";
import { TextAreaField } from "./FormFields";
import { Modal } from "./Modal";

/** The longest reason the server accepts. */
const REQUEST_REASON_MAX_LENGTH = 500;

/**
 * Collects the reason for a request to the Link holders.
 *
 * @param action What is asked: remove the link or confirm it.
 * @param onClose Closes the dialog without sending.
 * @param onSubmit Called with the trimmed reason; a rejection leaves the dialog open.
 */
export function LinkChangeRequestDialog({
  action, onClose, onSubmit,
}: {
  action: "remove" | "confirm";
  onClose: () => void;
  onSubmit: (reason: string) => Promise<void>;
}) {
  const strings = useStrings();
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const trimmed = reason.trim();

  async function submit() {
    setBusy(true);
    try {
      await onSubmit(trimmed);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      title={action === "remove" ? strings.artefactLinks.requestRemovalTitle : strings.artefactLinks.requestConfirmationTitle}
      onClose={onClose}
    >
      <div className="stack">
        <TextAreaField
          required label={strings.artefactLinks.requestReasonLabel} help={strings.help.linkRequestReason} value={reason}
          onChange={setReason}
          plainText="The reason is one note of at most 500 characters, sent to the Link holders and recorded in the history"
          inputProps={{ maxLength: REQUEST_REASON_MAX_LENGTH }}
        />
        <FormActions
          onCancel={onClose} onSave={() => void submit()} saveLabel={strings.artefactLinks.requestSend}
          saveDisabled={busy || trimmed === ""} cancelDisabled={busy}
        />
      </div>
    </Modal>
  );
}
