/**
 * Module: components/WithdrawDialog
 *
 * The one Withdraw dialog of every record type: a reason (the organisation's list as the project sees it), a note and,
 * for a Superseded withdrawal, the record that replaces it (docs/ux-style-guide.md, "Pattern: end states").
 *
 * Responsibilities:
 * - Offer the project's enabled reasons, ask for a note when the reason is Revoked and for a successor when it is
 *   Superseded and one is available, and hand the choice to `onWithdraw`.
 * - Search the successor among the records of the same type through the link finder, so the choice is a record the
 *   caller may open.
 *
 * Design decisions: a successor is offered only for a project's record (an organisation's own record has no project to
 * search in); the dialog closes only when the withdrawal was made, and keeps what was typed after a refusal.
 *
 * Dependencies: `api/endState`, `api/artefactLinks`, `Modal`, `FormActions`, `LabeledSelect`, `TextAreaField`.
 */
import { useEffect, useMemo, useState } from "react";

import { artefactLinksApi, type ArtefactLinkCandidate, type ArtefactLinksApi } from "../api/artefactLinks";
import type { WithdrawRequest, WithdrawalReasonRow } from "../api/endState";
import { toErrorMessage } from "../context/ToastContext";
import { t } from "../i18n/strings";
import { FormActions } from "./FormActions";
import { LabeledSelect } from "./LabeledSelect";
import { TextAreaField, TextField } from "./FormFields";
import { Modal } from "./Modal";

const strings = t();

/**
 * @param recordLabel The record's singular name ("Decision").
 * @param artefactType The record's registered type, searched for a successor.
 * @param recordId The record's id (excluded from the successor search).
 * @param projectId The project that owns the record; omit for an organisation's record (no successor search).
 * @param reasons The reasons offered (the project's effective list); disabled ones are not shown.
 * @param onWithdraw Makes the withdrawal; resolves true when it was made, which closes the dialog.
 * @param onClose Closes the dialog.
 * @param links Injectable link finder (stories); the real one by default.
 */
export function WithdrawDialog({
  recordLabel, artefactType, recordId, projectId, reasons, onWithdraw, onClose, links = artefactLinksApi,
}: {
  recordLabel: string;
  artefactType: string;
  recordId: string;
  projectId?: string;
  reasons: WithdrawalReasonRow[];
  onWithdraw: (request: WithdrawRequest) => Promise<boolean>;
  onClose: () => void;
  links?: ArtefactLinksApi;
}) {
  const offered = useMemo(() => reasons.filter((r) => r.is_enabled), [reasons]);
  const [reasonId, setReasonId] = useState("");
  const [note, setNote] = useState("");
  const [successor, setSuccessor] = useState<ArtefactLinkCandidate | null>(null);
  const [query, setQuery] = useState("");
  const [found, setFound] = useState<ArtefactLinkCandidate[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const reason = offered.find((r) => r.id === reasonId);
  const superseded = reason?.kind === "superseded";
  const revoked = reason?.kind === "revoked";

  const searching = superseded && Boolean(projectId) && query.trim().length >= 2;

  useEffect(() => {
    if (!searching || !projectId) return undefined;
    let active = true;
    links.candidates(projectId, artefactType, recordId, { otherType: artefactType, query: query.trim() })
      .then((result) => active && setFound(result.items.filter((item) => item.id !== recordId)))
      .catch(() => active && setFound([]));
    return () => {
      active = false;
    };
  }, [searching, projectId, artefactType, recordId, query, links]);

  const missing = !reason || (revoked && !note.trim());

  async function withdraw() {
    if (busy || missing || !reason) return;
    setBusy(true);
    setError(null);
    try {
      const made = await onWithdraw({
        reason_id: reason.id,
        note: note.trim() || undefined,
        ...(superseded && successor ? { successor_type: successor.type, successor_id: successor.id } : {}),
      });
      if (made) onClose();
    } catch (err) {
      setError(toErrorMessage(err, strings.endState.failed(recordLabel)));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={strings.endState.withdrawTitle(recordLabel)} onClose={onClose} dirty={!!note || !!successor}>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); void withdraw(); }}>
        <p style={{ margin: 0 }}>{strings.endState.withdrawIntro(recordLabel)}</p>
        {offered.length === 0 ? (
          <p className="text-muted" role="status">{strings.endState.noReasons}</p>
        ) : (
          <LabeledSelect
            label={strings.endState.reason} value={reasonId} onChange={setReasonId} required
            placeholder={strings.endState.reasonPlaceholder} help={strings.help.withdrawReason}
            options={offered.map((r) => ({ value: r.id, label: r.name }))}
          />
        )}
        {superseded && projectId && (
          successor ? (
            <div className="row" style={{ alignItems: "center", justifyContent: "space-between" }}>
              <span>{strings.endState.successorChosen(successor.label)}</span>
              <button type="button" className="btn btn-sm" onClick={() => setSuccessor(null)}>{strings.endState.successorClear}</button>
            </div>
          ) : (
            <div className="stack" style={{ gap: "var(--space-2)" }}>
              <TextField
                label={strings.endState.successor} value={query} onChange={setQuery} help={strings.help.withdrawSuccessor}
                placeholder={strings.endState.successorSearch}
              />
              {searching && found.length > 0 && (
                <ul className="menu-list" role="listbox" aria-label={strings.endState.successor} style={{ margin: 0, padding: 0, listStyle: "none" }}>
                  {found.map((item) => (
                    <li key={item.id} role="option" aria-selected={false}>
                      <button type="button" className="menu-item" onClick={() => setSuccessor(item)}>{item.label}</button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )
        )}
        <TextAreaField
          label={strings.endState.note} value={note} onChange={setNote} required={revoked} help={strings.help.withdrawNote}
          markdown="simple"
        />
        <FormActions
          onCancel={onClose} onSave={() => void withdraw()} saveLabel={strings.endState.withdraw}
          saveDisabled={busy || missing} saveTone="danger" error={error}
        />
      </form>
    </Modal>
  );
}
