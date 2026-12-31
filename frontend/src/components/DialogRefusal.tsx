/**
 * Module: components/DialogRefusal
 *
 * The refusal notice of an open dialog. A refusal made while a dialog is open (a link refused in the Add a link
 * dialog) is drawn at the top of that dialog's body, where the person is working, because the page's notice lies
 * behind the backdrop. It goes when the person dismisses it or the dialog closes.
 *
 * Dependencies: `api/refusal`, `RefusalNotice`.
 */
import { useEffect, useState, type ReactNode } from "react";

import { subscribeDialogRefusal, type Refusal } from "../api/refusal";
import { RefusalNotice } from "./RefusalNotice";

/**
 * Registers the calling dialog to receive refusals while it is mounted.
 *
 * @returns The notice to draw at the top of the dialog's body, or `null` while nothing is refused.
 */
export function useDialogRefusal(): ReactNode {
  const [refusal, setRefusal] = useState<Refusal | null>(null);
  useEffect(() => subscribeDialogRefusal(setRefusal), []);
  return refusal ? <RefusalNotice refusal={refusal} onDismiss={() => setRefusal(null)} /> : null;
}
