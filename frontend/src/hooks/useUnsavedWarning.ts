/**
 * Module: hooks/useUnsavedWarning
 *
 * The browser's own prompt before a tab closes or reloads while something is unsaved.
 *
 * Responsibilities: register one `beforeunload` listener while the caller says changes are at risk, and remove it when
 * they are not. Every editor, form dialog and grid that warns uses this hook, never its own listener.
 *
 * Design decisions: an editor that keeps a browser draft (`useEditorDraft`) reports only the changes the draft could
 * not keep, because the draft already protects the rest.
 */
import { useEffect } from "react";

import { useLatest } from "./useLatest";

/**
 * @param active Whether closing the tab would lose changes; the listener exists only while this is true.
 * @param isUnsaved Read when the browser is about to close, for a caller whose answer depends on the moment (a dialog
 *   measured from its fields); omitted, `active` alone decides.
 */
export function useUnsavedWarning(active: boolean, isUnsaved?: () => boolean): void {
  const check = useLatest(isUnsaved);
  useEffect(() => {
    if (!active) return undefined;
    const warn = (event: BeforeUnloadEvent) => {
      if (check.current && !check.current()) return;
      event.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [active, check]);
}
