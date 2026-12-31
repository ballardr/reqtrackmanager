/**
 * Module: hooks/useEndStateActions
 *
 * The end-state rows of a record's actions menu (docs/ux-style-guide.md, "Pattern: end states"): **Withdraw**,
 * **Abandon**, **Still needed**, **Reinstate**, **Restart** and **Reopen**, through the one set of routes every record type with end states shares
 * (`api/endState`), so no record type needs end-state code of its own.
 *
 * Responsibilities:
 * - Read where the record stands (`end-state`) and offer only the moves the server says the caller may make now, so a row
 *   is absent, never unavailable.
 * - Run each move behind its dialog (the Withdraw and Abandon dialog; a comment dialog for Reinstate, Restart and Reopen), report it
 *   with a toast and tell the page to reload the record.
 *
 * Design decisions: the hook holds no state rule of its own; it refreshes the end state after each move and whenever
 * `refreshKey` changes (the record's status), so a move made elsewhere on the page is reflected. A failure shows the
 * server's message and leaves the dialog's contents for another attempt.
 *
 * Dependencies: `api/endState`, `EndDialog`, `CommentConfirmDialog`, `ToastContext`.
 */
import { useCallback, useEffect, useState, type ReactNode } from "react";

import {
  endStateApi, type EndState, type EndStateApi, type EndStateOwner, type WithdrawRequest, type EndReasonRow,
} from "../api/endState";
import type { LifecyclePart } from "../api/lifecycleParts";
import type { ActionMenuItem } from "../components/ActionMenu";
import { CommentConfirmDialog } from "../components/CommentConfirmDialog";
import { EndDialog } from "../components/EndDialog";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { t } from "../i18n/strings";
import { useRecordRelationsVersion } from "../api/recordChanges";
import { useLoadOnChange } from "./useLoadOnChange";

const strings = t();

/** The record the end-state rows apply to. */
export interface EndStateTarget extends EndStateOwner {
  artefactType: string;
  recordId: string;
  /** Called after a move was made, so the page reloads the record. */
  onChanged: () => void;
  /** The label of each state, for the Reopen rows. */
  stateLabels?: Record<string, string>;
  /** Changes when the record's state changes elsewhere on the page, so the rows are read again. */
  refreshKey?: string;
  /** Injectable calls (stories); the real API by default. */
  api?: EndStateApi;
  /** Injectable finder of a successor (stories). */
  links?: React.ComponentProps<typeof EndDialog>["links"];
}

type Open = null | { kind: "withdraw" } | { kind: "abandon" } | { kind: "reinstate" } | { kind: "restart" } | { kind: "reopen"; to: string };

/**
 * @param target The page's record, or `undefined` for a page that offers no end-state moves (no request is made then).
 * @param recordLabel The record's singular name, used in titles and messages.
 * @returns `items` for the menu (empty while the server has not answered or no move is allowed), `dialog` for the header
 *   to draw, and the record's `endState` (for a page that shows the outcome).
 */
export function useEndStateActions(
  target: EndStateTarget | undefined, recordLabel: string,
): { items: ActionMenuItem[]; dialog: ReactNode; endState: EndState | null } {
  const { showToast } = useToast();
  const [state, setState] = useState<EndState | null>(null);
  const [reasons, setReasons] = useState<EndReasonRow[]>([]);
  const [loadedParts, setLoadedParts] = useState<{ key: string; rows: LifecyclePart[] }>({ key: "", rows: [] });
  const [open, setOpen] = useState<Open>(null);
  const calls = target?.api ?? endStateApi;
  const { projectId, organizationId, artefactType, recordId, refreshKey } = target ?? {
    projectId: undefined, organizationId: undefined, artefactType: "", recordId: "", refreshKey: undefined,
  };
  const hasOwner = Boolean(projectId || organizationId);

  const read = useCallback(async () => {
    if (!hasOwner || !artefactType || !recordId) return;
    try {
      setState(await calls.get({ projectId, organizationId }, artefactType, recordId));
    } catch {
      setState(null);
    }
  }, [projectId, organizationId, artefactType, recordId, calls, hasOwner]);

  const relationsVersion = useRecordRelationsVersion();
  useLoadOnChange(read, [projectId, organizationId, artefactType, recordId, refreshKey, relationsVersion]);

  useEffect(() => {
    if ((open?.kind !== "withdraw" && open?.kind !== "abandon") || !projectId) return undefined;
    let active = true;
    calls.reasons(projectId).then((rows) => active && setReasons(rows)).catch(() => active && setReasons([]));
    return () => {
      active = false;
    };
  }, [open, projectId, calls]);

  const hasParts = state?.has_parts === true;
  useEffect(() => {
    if (open?.kind !== "withdraw" || !projectId || !hasParts || !calls.parts) return undefined;
    let active = true;
    calls.parts(projectId, artefactType, recordId)
      .then((rows) => active && setLoadedParts({ key: `${artefactType}:${recordId}`, rows }))
      .catch(() => active && setLoadedParts({ key: "", rows: [] }));
    return () => {
      active = false;
    };
  }, [open, projectId, artefactType, recordId, hasParts, calls]);

  // `inDialog`: a refusal is thrown to the open dialog, which shows it beside its Withdraw button; otherwise it is a toast.
  const run = useCallback(async (move: () => Promise<EndState>, done: string, inDialog = false): Promise<boolean> => {
    try {
      const moved = await move();
      setState(moved);
      showToast(moved.restarted_as ? strings.endState.restartedAs(moved.restarted_as.code) : strings.endState.done(done), "success");
      target?.onChanged();
      return true;
    } catch (err) {
      if (inDialog) throw err;
      showToast(toErrorMessage(err, strings.endState.failed(recordLabel)), "error");
      return false;
    }
  }, [showToast, target, recordLabel]);

  /** Records that the record is still needed, then reads its standing again (the clock has restarted). */
  async function confirmStillNeeded() {
    try {
      await calls.stillNeeded({ projectId, organizationId }, artefactType, recordId);
      showToast(strings.stillNeeded.confirmed, "success");
      await read();
    } catch (err) {
      showToast(toErrorMessage(err, strings.stillNeeded.failed), "error");
    }
  }

  if (!target || !state) return { items: [], dialog: null, endState: state };
  const ownerOf: EndStateOwner = { projectId, organizationId };
  const items: ActionMenuItem[] = [];
  if (state.can_withdraw) items.push({ key: "withdraw", label: strings.endState.withdraw, danger: true, onSelect: () => setOpen({ kind: "withdraw" }) });
  if (state.can_abandon) items.push({ key: "abandon", label: strings.endState.abandon, danger: true, onSelect: () => setOpen({ kind: "abandon" }) });
  if (state.stale?.can_confirm) items.push({ key: "still-needed", label: strings.stillNeeded.action, onSelect: () => void confirmStillNeeded() });
  if (state.can_reinstate) items.push({ key: "reinstate", label: strings.endState.reinstate, onSelect: () => setOpen({ kind: "reinstate" }) });
  if (state.can_restart) items.push({ key: "restart", label: strings.endState.restart, onSelect: () => setOpen({ kind: "restart" }) });
  for (const to of state.reopen_to) {
    const label = target.stateLabels?.[to];
    items.push({
      key: `reopen-${to}`, label: label && state.reopen_to.length > 1 ? `${strings.endState.reopen}: ${label}` : strings.endState.reopen,
      onSelect: () => setOpen({ kind: "reopen", to }),
    });
  }
  const close = () => setOpen(null);
  let dialog: ReactNode = null;
  if (open?.kind === "withdraw" || open?.kind === "abandon") {
    const abandoning = open.kind === "abandon";
    dialog = (
      <EndDialog
        endKind={abandoning ? "abandoned" : "withdrawn"} recordLabel={recordLabel} artefactType={target.artefactType} recordId={target.recordId} projectId={projectId}
        reasons={reasons} parts={abandoning || loadedParts.key !== `${target.artefactType}:${target.recordId}` ? [] : loadedParts.rows} links={target.links} onClose={close}
        onEnd={(request: WithdrawRequest) => run(
          () => (abandoning ? calls.abandon : calls.withdraw)(ownerOf, target.artefactType, target.recordId, request),
          abandoning ? strings.endState.abandonedToast : strings.endState.withdrawnToast, true,
        )}
      />
    );
  } else if (open?.kind === "reinstate") {
    dialog = (
      <CommentConfirmDialog
        title={strings.endState.reinstateTitle(recordLabel)} intro={strings.endState.reinstateIntro}
        confirmLabel={strings.endState.reinstate} commentLabel={strings.endState.comment} commentRequired onCancel={close}
        onConfirm={async (comment) => { if (await run(() => calls.reinstate(ownerOf, target.artefactType, target.recordId, comment), strings.endState.reinstatedToast)) close(); }}
      />
    );
  } else if (open?.kind === "restart") {
    dialog = (
      <CommentConfirmDialog
        title={strings.endState.restartTitle(recordLabel)} intro={strings.endState.restartIntro}
        confirmLabel={strings.endState.restart} commentLabel={strings.endState.comment} onCancel={close}
        onConfirm={async (comment) => { if (await run(() => calls.restart(ownerOf, target.artefactType, target.recordId, comment), strings.endState.restartedToast)) close(); }}
      />
    );
  } else if (open?.kind === "reopen") {
    const to = open.to;
    dialog = (
      <CommentConfirmDialog
        title={strings.endState.reopenTitle(recordLabel)} intro={strings.endState.reopenIntro}
        confirmLabel={strings.endState.reopen} commentLabel={strings.endState.comment} onCancel={close}
        onConfirm={async (comment) => { if (await run(() => calls.reopen(ownerOf, target.artefactType, target.recordId, to, comment), strings.endState.reopenedToast)) close(); }}
      />
    );
  }
  return { items, dialog, endState: state };
}
