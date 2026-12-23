/**
 * Module: components/DialogHeaderActions
 *
 * Draws a run-or-download control where the dialog's actions belong (docs/ux-style-guide.md, "Pattern: form header").
 *
 * - Inside a `Modal` or `SidePanel` the children are portalled into the pinned header, so a long parameter form never
 *   pushes the control below the fold, and `trailing` (the reason a control is unavailable) stays in the body.
 * - Outside a dialog the children and `trailing` sit in one row, where the control always was.
 * - It does not mark the dialog as a form: a report run holds nothing unsaved, so closing never asks to discard.
 *   `FormActions` is the component for a dialog that saves something.
 */
import type { ReactNode } from "react";
import { createPortal } from "react-dom";

import { useDialogSlots } from "./dialogSlots";

/**
 * @param children The controls (a button, a button with a menu).
 * @param trailing Text beside the controls outside a dialog; in a dialog it follows the body's content instead.
 */
export function DialogHeaderActions({ children, trailing }: { children: ReactNode; trailing?: ReactNode }) {
  const slot = useDialogSlots()?.actions ?? null;
  if (slot) {
    return (
      <>
        {createPortal(<div className="row">{children}</div>, slot)}
        {trailing}
      </>
    );
  }
  return (
    <div className="row">
      {children}
      {trailing}
    </div>
  );
}
