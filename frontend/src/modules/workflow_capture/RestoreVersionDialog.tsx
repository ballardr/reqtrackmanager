/**
 * Module: modules/workflow_capture/RestoreVersionDialog
 *
 * The confirmation before a kept version is restored as the draft, with the choice the server asks for when the restore
 * would remove steps that have links or comments.
 *
 * External dependencies: `ConfirmDialog`, `LabeledSelect`.
 */
import { useState } from "react";

import { ConfirmDialog } from "../../components/ConfirmDialog";
import { LabeledSelect } from "../../components/LabeledSelect";

/** The version a restore is asked for. */
export interface RestorableVersion {
  id: string;
  version_no: number;
}

/**
 * Asks before a restore, and what happens to linked steps once the server has named them.
 *
 * @param version The version being restored.
 * @param steps The codes of the steps the restore would remove that have links or comments; `null` before the server names any.
 * @param onConfirm Runs the restore, with the choice for linked steps when there are any.
 * @param onCancel Closes the dialog.
 */
export function RestoreVersionDialog({
  version, steps, onConfirm, onCancel,
}: {
  version: RestorableVersion;
  steps: string[] | null;
  onConfirm: (linkedSteps?: "keep" | "delete") => void;
  onCancel: () => void;
}) {
  const [choice, setChoice] = useState<"keep" | "delete">("keep");
  return (
    <ConfirmDialog
      title={`Restore version ${version.version_no}?`}
      confirmTone={steps && choice === "delete" ? "danger" : "primary"}
      confirmLabel="Restore"
      message={
        <span className="stack" style={{ gap: "var(--space-3)" }}>
          <span>The version&apos;s content becomes the draft. The content as it stands is kept as a version first.</span>
          {steps && (
            <>
              <span>These steps are not in the version and have links or comments: {steps.join(", ")}.</span>
              <LabeledSelect
                helpNotNeeded
                label="These steps"
                placeholder={null}
                value={choice}
                onChange={(value) => setChoice(value === "delete" ? "delete" : "keep")}
                options={[{ value: "keep", label: "Keep them" }, { value: "delete", label: "Delete them and their links" }]}
              />
            </>
          )}
        </span>
      }
      onConfirm={() => onConfirm(steps ? choice : undefined)}
      onCancel={onCancel}
    />
  );
}
