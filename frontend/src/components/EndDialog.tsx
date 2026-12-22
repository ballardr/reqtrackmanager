/**
 * Module: components/EndDialog
 *
 * The one Withdraw and Abandon dialog of every record type: a reason (the organisation's list as the project sees it), a
 * note and, for a Superseded or Replaced end, the record that replaces it (docs/ux-style-guide.md, "Pattern: end states").
 *
 * Responsibilities:
 * - Offer the project's enabled reasons that serve the end being made, ask for a note when the reason is Revoked and for a
 *   successor when it is Superseded or Replaced and one is available, and hand the choice to `onEnd`.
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
import { SUCCESSOR_REASON_KINDS, type EndKind, type EndReasonRow, type WithdrawRequest } from "../api/endState";
import { toErrorMessage } from "../context/ToastContext";
import { t } from "../i18n/strings";
import type { LifecyclePart } from "../api/lifecycleParts";
import { FormActions } from "./FormActions";
import { partKey } from "./lifecyclePartKey";
import { WithdrawalPartsList } from "./LifecyclePartsList";
import { LabeledSelect } from "./LabeledSelect";
import { TextAreaField, TextField } from "./FormFields";
import { Modal } from "./Modal";

const strings = t();

/**
 * @param endKind Withdraw (a record in force) or Abandon (one that never was); filters the reasons offered.
 * @param recordLabel The record's singular name ("Decision").
 * @param artefactType The record's registered type, searched for a successor.
 * @param recordId The record's id (excluded from the successor search).
 * @param projectId The project that owns the record; omit for an organisation's record (no successor search).
 * @param reasons The reasons offered (the project's effective list); disabled ones are not shown.
 * @param parts The parts a withdrawal can take with the record (empty for a type with none); the offered ones are ticked and sent with the reason.
 * @param onEnd Makes the end; resolves true when it was made, which closes the dialog.
 * @param onClose Closes the dialog.
 * @param links Injectable link finder (stories); the real one by default.
 */
export function EndDialog({
  endKind, recordLabel, artefactType, recordId, projectId, reasons, parts = [], onEnd, onClose, links = artefactLinksApi,
}: {
  endKind: EndKind;
  recordLabel: string;
  artefactType: string;
  recordId: string;
  projectId?: string;
  reasons: EndReasonRow[];
  parts?: LifecyclePart[];
  onEnd: (request: WithdrawRequest) => Promise<boolean>;
  onClose: () => void;
  links?: ArtefactLinksApi;
}) {
  const offered = useMemo(
    () => reasons.filter((r) => r.is_enabled && (r.end_kind === null || r.end_kind === endKind)),
    [reasons, endKind],
  );
  const [reasonId, setReasonId] = useState("");
  const [note, setNote] = useState("");
  const [successor, setSuccessor] = useState<ArtefactLinkCandidate | null>(null);
  const [query, setQuery] = useState("");
  const [found, setFound] = useState<ArtefactLinkCandidate[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // The parts the person has unticked; every offered part is ticked until then, including parts that arrive after the dialog opens.
  const [unticked, setUnticked] = useState<ReadonlySet<string>>(new Set());
  const selectedParts = useMemo(
    () => new Set(parts.filter((part) => part.offered && part.blocked === null && !unticked.has(partKey(part))).map(partKey)),
    [parts, unticked],
  );

  const abandoning = endKind === "abandoned";
  const reason = offered.find((r) => r.id === reasonId);
  const offersSuccessor = reason?.kind !== undefined && reason.kind !== null && SUCCESSOR_REASON_KINDS.includes(reason.kind);
  const revoked = reason?.kind === "revoked";

  const searching = offersSuccessor && Boolean(projectId) && query.trim().length >= 2;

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

  async function end() {
    if (busy || missing || !reason) return;
    setBusy(true);
    setError(null);
    try {
      const made = await onEnd({
        reason_id: reason.id,
        note: note.trim() || undefined,
        ...(offersSuccessor && successor ? { successor_type: successor.type, successor_id: successor.id } : {}),
        ...(selectedParts.size > 0
          ? { parts: parts.filter((part) => selectedParts.has(partKey(part))).map((part) => ({ artefact_type: part.artefact_type, id: part.id })) }
          : {}),
      });
      if (made) onClose();
    } catch (err) {
      setError(toErrorMessage(err, strings.endState.failed(recordLabel)));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={abandoning ? strings.endState.abandonTitle(recordLabel) : strings.endState.withdrawTitle(recordLabel)} onClose={onClose} dirty={!!note || !!successor}>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); void end(); }}>
        <p style={{ margin: 0 }}>{abandoning ? strings.endState.abandonIntro(recordLabel) : strings.endState.withdrawIntro(recordLabel)}</p>
        {offered.length === 0 ? (
          <p className="text-muted" role="status">{strings.endState.noReasons}</p>
        ) : (
          <LabeledSelect
            label={strings.endState.reason} value={reasonId} onChange={setReasonId} required
            placeholder={strings.endState.reasonPlaceholder} help={abandoning ? strings.help.abandonReason : strings.help.withdrawReason}
            options={offered.map((r) => ({ value: r.id, label: r.name }))}
          />
        )}
        {offersSuccessor && projectId && (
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
        {!abandoning && parts.length > 0 && (
          <WithdrawalPartsList
            parts={parts} selected={selectedParts}
            onChange={(next) => setUnticked(new Set(parts.filter((part) => part.offered && !next.has(partKey(part))).map(partKey)))}
          />
        )}
        <FormActions
          onCancel={onClose} onSave={() => void end()} saveLabel={abandoning ? strings.endState.abandon : strings.endState.withdraw}
          saveDisabled={busy || missing} saveTone="danger" error={error}
        />
      </form>
    </Modal>
  );
}
