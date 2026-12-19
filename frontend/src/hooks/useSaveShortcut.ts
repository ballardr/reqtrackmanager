/**
 * Module: hooks/useSaveShortcut
 *
 * The Save key for an editor that has a Save action: Cmd+S on Apple devices and Ctrl+S elsewhere.
 *
 * Responsibilities:
 * - Match the platform's key (the other platform's modifier is never accepted, so the Windows key is left alone).
 * - Act while an editor is mounted and enabled, wherever focus is, including a text field (the browser's own Save page
 *   dialog is suppressed only when the editor takes the key); not while a dialog, menu or pop-over is open.
 *
 * Design decisions: one document listener in the capture phase, as `useHistoryShortcuts`; `preventDefault` is called only
 * when the editor has something to save, so the browser keeps the key otherwise.
 */
import { useEffect } from "react";

import { useLatest } from "./useLatest";
import { overlayIsOpen } from "../utils/keyboardTargets";
import { isApplePlatform } from "../utils/platform";

/** The fields of a keyboard event the match reads. */
export type SaveKeyEvent = Pick<KeyboardEvent, "key" | "ctrlKey" | "metaKey" | "shiftKey" | "altKey">;

/**
 * @param event The key press.
 * @param apple Whether the device is an Apple one.
 * @returns True for the platform's Save key.
 */
export function isSaveKey(event: SaveKeyEvent, apple: boolean): boolean {
  if (event.altKey || event.shiftKey) return false;
  if (apple ? !event.metaKey || event.ctrlKey : !event.ctrlKey || event.metaKey) return false;
  return event.key.toLowerCase() === "s";
}

/**
 * @param save Stores the editor's changes.
 * @param enabled False when the editor is read-only, has nothing to save or is already saving; the browser then keeps the key.
 */
export function useSaveShortcut(save: () => void, enabled: boolean): void {
  const latest = useLatest({ save, enabled });
  useEffect(() => {
    const apple = isApplePlatform();
    function onKeyDown(event: KeyboardEvent) {
      if (event.defaultPrevented || event.isComposing || !isSaveKey(event, apple) || overlayIsOpen()) return;
      if (!latest.current.enabled) return;
      event.preventDefault();
      latest.current.save();
    }
    document.addEventListener("keydown", onKeyDown, true);
    return () => document.removeEventListener("keydown", onKeyDown, true);
  }, [latest]);
}
