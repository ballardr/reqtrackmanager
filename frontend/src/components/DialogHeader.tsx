/**
 * Module: components/DialogHeader
 *
 * The header every `Modal` and `SidePanel` shares: title, the form's actions and the close button in one pinned
 * row, with the save error beneath (docs/ux-style-guide.md, "Pattern: form header").
 *
 * - `DialogFrame` lays a dialog out as a fixed header over a scrolling body, so Save stays reachable on a long form.
 * - The header's two mount points (actions, error) are exposed through `dialogSlots.ts` to `FormActions`, which
 *   portals into them; React events, context and closures cross a portal, so a form needs no change.
 * - A `Popover` provides `null` slots, so an inline form in a popover keeps its own buttons.
 * - A movable dialog's header is its drag handle and holds the move button (`useMovableDialog`).
 *
 * Dependencies: lucide-react (close icon), i18n strings, `DialogMoveHandle`.
 */
import { X } from "lucide-react";
import { useMemo, useState, type ReactNode, type RefObject } from "react";

import { t } from "../i18n/strings";
import { useDialogRefusal } from "./DialogRefusal";
import { DialogMoveHandle } from "./DialogMoveHandle";
import { DialogSlotContext } from "./dialogSlots";
import { NoHeading } from "./headingActions";
import type { MovableDialog } from "./useMovableDialog";

const strings = t();

/** What `useDialogGuard` hands the frame: the body to watch for edits, the form-presence hook and the settled hook. */
export interface DialogGuardFrame {
  bodyRef: RefObject<HTMLDivElement | null>;
  registerForm: () => () => void;
  registerSettled: () => () => void;
}

/**
 * The inside of a dialog card: pinned header (title, actions, close, save error) over a scrolling body.
 * The caller supplies the outer card and its size; this fills it.
 *
 * @param title The dialog title; the heading unless `heading` is given.
 * @param heading Drawn content for the heading (a code muted before a name), in place of the title text.
 * @param onClose Called by the close (x) button.
 * @param guard The unsaved-changes guard's wiring (`useDialogGuard`); omit it for an unguarded dialog.
 * @param move The dialog's movement (`useMovableDialog`); omit it, or pass `null`, for a dialog that stays centred.
 * @param children The dialog body; it scrolls, the header does not. A refusal made while the dialog is open is drawn at its top (`useDialogRefusal`).
 */
export function DialogFrame({
  title, heading, onClose, guard, move, children,
}: { title: string; heading?: ReactNode; onClose: () => void; guard?: DialogGuardFrame; move?: MovableDialog | null; children: ReactNode }) {
  const [actions, setActions] = useState<HTMLElement | null>(null);
  const [error, setError] = useState<HTMLElement | null>(null);
  const registerForm = guard?.registerForm;
  const registerSettled = guard?.registerSettled;
  const slots = useMemo(() => ({ actions, error, registerForm, registerSettled }), [actions, error, registerForm, registerSettled]);
  const refusal = useDialogRefusal();

  return (
    <DialogSlotContext.Provider value={slots}>
      <div className={move ? "dialog-header dialog-header--movable" : "dialog-header"} onPointerDown={move?.onHeaderPointerDown}>
        <div className="dialog-header-row">
          <h2 className="dialog-title">{heading ?? title}</h2>
          <div className="dialog-header-controls">
            <div ref={setActions} className="dialog-header-actions" />
            {move && <DialogMoveHandle move={move} />}
            <button className="btn" onClick={onClose} aria-label={strings.common.close} title={strings.common.close}>
              <X />
            </button>
          </div>
        </div>
        <div ref={setError} />
      </div>
      <div ref={guard?.bodyRef} className="dialog-body stack"><NoHeading>{refusal}{children}</NoHeading></div>
    </DialogSlotContext.Provider>
  );
}
