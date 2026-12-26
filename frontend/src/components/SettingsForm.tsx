/**
 * Module: components/SettingsForm
 *
 * The form of one group of settings that is saved together (docs/ux-style-guide.md, Principle 7 and "Pattern: settings
 * group save"): its fields and one Save, drawn at the end of the group's heading row.
 *
 * Responsibilities: Save is unavailable until something changed and while a save is in flight; success is a toast
 * (nothing persistent is drawn, so a later edit never sits beside an outdated "Saved"); a failure is drawn beside the
 * button that was pressed until the next attempt. A second Save stands beneath the fields only while they are taller than
 * one and a half windows, where the heading is out of sight. A lone toggle or a per-row control is not a settings group
 * and saves at once.
 *
 * Design decisions: Save goes to the nearest heading that offers a place (`SaveSlotContext`: `HeadedSection`,
 * `CollapsibleSection`, `DetailCard`) and to a row above the fields when none does; the button names its form through the
 * `form` attribute, so Enter in a field submits as in any form. Only this form's own Save submits it: a dialog drawn from
 * the fields, or a button in them, never does. The caller owns the field state and `dirty`, so each page keeps its own
 * partial-update payload; `onSave` throws to report a failure, so the component never knows the request, and resolves
 * `false` when the person declined a confirmation of its own, which shows no success message and keeps the draft. A save
 * whose effect is wide (binding every project of an organisation) passes `confirm`: Save then asks first (a Tier 1
 * `ConfirmDialog`) and saves only on the person's confirmation.
 */
import { useContext, useId, useState, type FormEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";

import { toErrorMessage, useToast } from "../context/ToastContext";
import { useTallerThanViewport } from "../hooks/useTallerThanViewport";
import { t } from "../i18n/strings";
import { ConfirmDialog } from "./ConfirmDialog";
import { SaveSlotContext } from "./headingActionsContext";
import { InlineMessage } from "./InlineMessage";

const strings = t();

/** How many window heights the fields must exceed before the foot repeats Save. */
const FOOT_SAVE_WINDOWS = 1.5;

/** Which Save was pressed, so a failure is drawn beside it. */
type SavePlace = "top" | "foot";

/**
 * @param dirty Whether any field differs from the saved value; Save is unavailable while false. A caller with an invalid
 *   draft passes false as well.
 * @param onSave Saves the fields; rejects with an error to report a failure (its message is shown beside Save);
 *   resolves `false` when nothing was saved because the person declined.
 * @param successMessage The toast shown after a successful save.
 * @param saveName The accessible name of Save where a page has several ("Save branding"); it starts with "Save", the
 *   visible text.
 * @param actions Other controls of the group, drawn before the top Save (a reset to the default).
 * @param confirm When `when` is true, Save asks `title` / `message` first and saves only after `confirmLabel` is chosen.
 * @param readOnly True for a person who may not change the group: no Save is drawn.
 * @param children The group's fields.
 */
export function SettingsForm({
  dirty, onSave, successMessage, saveName, actions, confirm, readOnly = false, children,
}: {
  dirty: boolean;
  onSave: () => Promise<unknown>;
  successMessage: string;
  saveName?: string;
  actions?: ReactNode;
  confirm?: { when: boolean; title: string; message: string; confirmLabel: string };
  readOnly?: boolean;
  children: ReactNode;
}) {
  const { showToast } = useToast();
  const formId = useId();
  const slot = useContext(SaveSlotContext);
  const [fields, setFields] = useState<HTMLElement | null>(null);
  const long = useTallerThanViewport(fields, FOOT_SAVE_WINDOWS);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<{ text: string; place: SavePlace } | null>(null);
  const [asking, setAsking] = useState<SavePlace | null>(null);

  function submit(event: FormEvent<HTMLFormElement>) {
    // The submit event of a form in a dialog opened from the fields bubbles here through the React tree.
    if (event.target !== event.currentTarget) return;
    event.preventDefault();
    const submitter = (event.nativeEvent as SubmitEvent).submitter;
    const place = submitter?.dataset.settingsSave as SavePlace | undefined;
    if (submitter && !place) return;
    if (!dirty || saving || readOnly) return;
    if (confirm?.when) setAsking(place ?? "top");
    else void save(place ?? "top");
  }

  async function save(place: SavePlace) {
    setError(null);
    setSaving(true);
    try {
      if ((await onSave()) !== false) showToast(successMessage);
    } catch (err) {
      setError({ text: toErrorMessage(err, strings.common.error), place });
    } finally {
      setSaving(false);
    }
  }

  const saveButton = (place: SavePlace) => (
    <button type="submit" form={formId} data-settings-save={place} className="btn btn-primary" aria-label={saveName} disabled={!dirty || saving}>
      {strings.common.save}
    </button>
  );
  const top = readOnly && !actions ? null : <>{actions}{!readOnly && saveButton("top")}</>;
  const messageAt = (place: SavePlace) => (error?.place === place ? <InlineMessage>{error.text}</InlineMessage> : null);

  return (
    <form id={formId} className="stack" onSubmit={submit}>
      {top && (slot ? slot.target && createPortal(top, slot.target) : <div className="row" style={{ justifyContent: "flex-end" }}>{top}</div>)}
      {messageAt("top")}
      <div ref={setFields} className="stack">{children}</div>
      {long && !readOnly && (
        <div className="stack" style={{ alignItems: "flex-start" }}>
          {messageAt("foot")}
          {saveButton("foot")}
        </div>
      )}
      {asking && confirm && (
        <ConfirmDialog
          title={confirm.title} message={confirm.message} confirmLabel={confirm.confirmLabel}
          onCancel={() => setAsking(null)} onConfirm={() => { setAsking(null); void save(asking); }}
        />
      )}
    </form>
  );
}
