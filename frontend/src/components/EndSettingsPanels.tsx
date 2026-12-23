/**
 * Module: components/EndSettingsPanels
 *
 * Administration of how records leave force, at two tiers: the withdrawal reasons (a name over a closed kind) and the
 * reinstate window (the days after a withdrawal in which Reinstate is offered). The organisation's panels set the
 * defaults every project sees; a project's panels rename, hide or add reasons and may set its own window.
 *
 * Responsibilities:
 * - `OrgEndReasonsPanel` and `ProjectEndReasonsPanel`: thin wrappers over the shared type vocabulary
 *   panels (hide and restore of organisation defaults included), with the reason's kind as the extra text field.
 * - `ReinstateWindowPanel`: the window of one tier, as a mode (Inherited, a number of days, Never, No limit) and a day count.
 *
 * Design decisions: gating is server-side (an organisation administrator, or project settings authority), so the panels
 * render their controls and a refusal appears as a toast.
 *
 * External dependencies: `api/endReasons`, `TypeVocabularyPanels`, `LabeledSelect`, `FormFields`.
 */
import { useState } from "react";

import { reinstateWindowApi, endReasonApi, type ReinstateWindow } from "../api/endReasons";
import { END_REASON_KIND_LABEL } from "../api/endState";
import { useStrings } from "../context/TerminologyContext";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { labelOptions } from "../utils/labelOptions";
import { TextField } from "./FormFields";
import { LabeledSelect } from "./LabeledSelect";
import { OrgTypeVocabularyPanel, ProjectTypeVocabularyPanel, type VocabularyTextField } from "./TypeVocabularyPanels";

/** The kind column both tiers carry. */
function kindField(strings: ReturnType<typeof useStrings>): VocabularyTextField {
  return {
    key: "kind", label: strings.endSettings.kind, placeholder: strings.endSettings.kindPlaceholder,
    ariaLabel: strings.endSettings.kind, track: "minmax(10rem, 1fr)", help: strings.endSettings.kindHelp,
    options: labelOptions(END_REASON_KIND_LABEL),
  };
}

/** @param orgId The organisation whose reasons to administer. */
export function OrgEndReasonsPanel({ orgId }: { orgId: string }) {
  const strings = useStrings();
  return (
    <OrgTypeVocabularyPanel
      orgId={orgId} noun={strings.endSettings.noun} api={endReasonApi.org} textField={kindField(strings)}
    />
  );
}

/** @param projectId The project whose view of the reasons to administer. */
export function ProjectEndReasonsPanel({ projectId }: { projectId: string }) {
  const strings = useStrings();
  return (
    <ProjectTypeVocabularyPanel
      projectId={projectId} noun={strings.endSettings.noun} api={endReasonApi.project} textField={kindField(strings)}
    />
  );
}

type Mode = "inherit" | "days" | "never" | "unlimited";

/** @param window A tier's window. @returns The mode its own setting is in. */
function modeOf(window: ReinstateWindow): Mode {
  if (!window.has_setting) return "inherit";
  if (window.days === null) return "unlimited";
  return window.days === 0 ? "never" : "days";
}

/**
 * @param organizationId Set for the organisation's window.
 * @param projectId Set for a project's window.
 */
export function ReinstateWindowPanel({ organizationId, projectId }: { organizationId?: string; projectId?: string }) {
  const strings = useStrings();
  const { showToast } = useToast();
  const copy = strings.endSettings;
  const calls = projectId ? reinstateWindowApi.project(projectId) : reinstateWindowApi.org(organizationId ?? "");
  const [window, setWindow] = useState<ReinstateWindow | null>(null);
  const [mode, setMode] = useState<Mode>("inherit");
  const [days, setDays] = useState("30");

  useLoadOnChange(() => calls.get().then((found) => {
    setWindow(found);
    setMode(modeOf(found));
    if (found.days) setDays(String(found.days));
  }).catch((err) => showToast(toErrorMessage(err, copy.failed), "error")), [organizationId, projectId]);

  async function save() {
    try {
      const saved = mode === "inherit" ? await calls.clear()
        : await calls.set(mode === "never" ? 0 : mode === "unlimited" ? null : Math.max(0, Math.floor(Number(days) || 0)));
      setWindow(saved);
      showToast(copy.saved);
    } catch (err) {
      showToast(toErrorMessage(err, copy.failed), "error");
    }
  }

  if (!window) return null;
  const inForce = window.effective_days === null ? copy.unlimited : window.effective_days === 0 ? copy.never : copy.daysValue(window.effective_days);
  return (
    <div className="stack">
      <LabeledSelect
        label={copy.mode} value={mode} onChange={(next) => setMode(next as Mode)} placeholder={null} autoWidth help={copy.windowHelp}
        options={[
          { value: "inherit", label: copy.modeInherit },
          { value: "days", label: copy.modeDays },
          { value: "never", label: copy.modeNever },
          { value: "unlimited", label: copy.modeUnlimited },
        ]}
      />
      {mode === "days" && (
        <TextField label={copy.days} value={days} onChange={setDays} inputProps={{ type: "number", min: 1, max: 36500 }} helpNotNeeded />
      )}
      <p className="text-muted" style={{ margin: 0 }}>{copy.inForce(inForce, window.effective_source)}</p>
      <div><button className="btn btn-primary" onClick={() => void save()}>{copy.save}</button></div>
    </div>
  );
}
