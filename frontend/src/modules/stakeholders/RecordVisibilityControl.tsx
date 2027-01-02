/**
 * Module: modules/stakeholders/RecordVisibilityControl
 *
 * The "Visibility in this project" field on an organisation Stakeholder's or Persona's detail page when opened from a
 * project: states whether this project has an override of its own (`OverridePill`, style guide "Pattern: platform
 * default vs. override") and offers "Hide from this project". Hiding is reversible and non-destructive, so it is a
 * tier-1 `ConfirmDialog` that says what stays recorded. A hidden record never reaches this page (the project API
 * treats it as absent); it is shown again from the list's "Show hidden" filter, so the only override seen here is an
 * explicit "shown" that beats a parent project's hide.
 *
 * Purely presentational: the parent owns the API calls and navigation.
 */
import { useState } from "react";

import { ConfirmDialog } from "../../components/ConfirmDialog";
import { OverridePill } from "../../components/OverridePill";
import { RecordFieldGroup } from "../../components/RecordDetailParts";
import { STAKEHOLDERS_HELP } from "./help";

export function RecordVisibilityControl({
  record,
  noun,
  consequence,
  onHide,
  onReset,
  readOnly = false,
}: {
  record: { name: string; hidden_override: boolean | null };
  /** "Stakeholder" or "Persona", for the labels. */
  noun: string;
  /** What hiding stops, completing "It will no longer appear in this project's {noun}s or be offered when …". */
  consequence: string;
  /** Hides the record from the project; called once the dialog is confirmed. */
  onHide: () => void;
  /** Removes the project's own "shown" override, reverting to what a parent project decides. */
  onReset: () => void;
  /** State the visibility without the controls, for a reader who may not change it. */
  readOnly?: boolean;
}) {
  const [confirming, setConfirming] = useState(false);
  const shownDespiteParent = record.hidden_override === false;

  return (
    <RecordFieldGroup help={STAKEHOLDERS_HELP.recordVisibility} label="Visibility in this project" gap="0.35rem">
      <div className="row" style={{ gap: "var(--space-4)", alignItems: "center", flexWrap: "wrap" }}>
        <span data-testid="project-visibility">
          {shownDespiteParent ? "Shown, although a parent project hides it" : "Visible"}
        </span>
        <OverridePill
          custom={shownDespiteParent}
          defaultLabel="Shared by the organisation"
          resetLabel="Use inherited value"
          onReset={readOnly ? undefined : onReset}
        />
        {!readOnly && (
          <button className="btn" onClick={() => setConfirming(true)}>
            Hide from this project
          </button>
        )}
      </div>
      {!readOnly && (
        <span className="text-muted" style={{ fontSize: "0.8rem" }}>
          Hiding applies to this project and any child project without its own setting. Other projects are unaffected.
        </span>
      )}

      {confirming && (
        <ConfirmDialog
          title={`Hide ${record.name} from this project?`}
          message={
            `It will no longer appear in this project's ${noun}s or be offered when ${consequence}. Nothing is ` +
            "deleted: existing links stay recorded and reappear if you show it again from the list's " +
            "\"Show hidden\" filter."
          }
          confirmLabel="Hide"
          onConfirm={() => { setConfirming(false); onHide(); }}
          onCancel={() => setConfirming(false)}
        />
      )}
    </RecordFieldGroup>
  );
}
