/**
 * Module: modules/decisions/comparisons/RecommendOptionsDialog
 *
 * Marks the recommended options while a comparison is still being worked on, with a reason where they are not the highest ranked.
 *
 * External dependencies: `RecommendedOptionsField`, `recommendation`.
 */
import { useState } from "react";

import { FormActions } from "../../../components/FormActions";
import { TextAreaField } from "../../../components/FormFields";
import { Modal } from "../../../components/Modal";
import { COMPARISONS_HELP } from "./help";
import { needsReason } from "./recommendation";
import { RecommendedOptionsField } from "./RecommendedOptionsField";
import type { RankedOption } from "./types";

/**
 * @param options Every option with its place in the result.
 * @param reason The reason recorded already, if any.
 * @param error The message of the last refused save.
 * @param onSave Receives the ids and the reason.
 * @param onClose Closes the dialog.
 */
export function RecommendOptionsDialog({ options, reason: recorded, error, onSave, onClose }: {
  options: RankedOption[];
  reason: string | null;
  error?: string | null;
  onSave: (optionIds: string[], reason: string | null) => void;
  onClose: () => void;
}) {
  const [chosen, setChosen] = useState(options.filter((o) => o.is_recommended).map((o) => o.option_id));
  const [reason, setReason] = useState(recorded ?? "");
  const reasonNeeded = needsReason(options, chosen);
  return (
    <Modal title="Recommend options" onClose={onClose}>
      <div className="stack">
        <RecommendedOptionsField options={options} chosen={chosen} onChange={setChosen} />
        {reasonNeeded && (
          <TextAreaField
            markdown="math" required label="Reason for the recommendation" help={COMPARISONS_HELP.recommendationReason} value={reason} onChange={setReason}
          />
        )}
        <FormActions
          error={error} onCancel={onClose} saveDisabled={reasonNeeded && !reason.trim()} onSave={() => onSave(chosen, reasonNeeded ? reason : null)}
        />
      </div>
    </Modal>
  );
}
