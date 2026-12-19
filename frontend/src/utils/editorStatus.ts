/**
 * Module: utils/editorStatus
 *
 * The one sentence an editor with a browser draft shows to say where its work is (`AutoSaveStatus`).
 *
 * Responsibilities: choose the sentence from what is true now, in one order for every editor: something that stopped
 * saving, a save under way, unsaved changes kept (or not kept) in this browser, then the last save.
 */

/** The wording and whether it reports something that needs attention. */
export interface SaveStatusLine {
  status: string;
  problem: boolean;
}

/** @returns A clock time such as "14:05" in the person's locale. */
const time = (at: Date) => at.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

/**
 * @param notSaved Why saving has stopped ("the diagram was changed by someone else"), or null when it has not.
 * @param saving Whether a save is under way.
 * @param autosave Whether Auto-save is on.
 * @param dirty Whether there are unsaved changes.
 * @param draftKept Whether the browser draft of the unsaved changes could be kept.
 * @param savedAt When the last save stored the changes, or null when nothing has been stored yet.
 * @returns The status sentence.
 */
export function saveStatusLine({
  notSaved, saving, autosave, dirty, draftKept, savedAt,
}: {
  notSaved: string | null;
  saving: boolean;
  autosave: boolean;
  dirty: boolean;
  draftKept: boolean;
  savedAt: Date | null;
}): SaveStatusLine {
  if (notSaved !== null) return { status: `Not saved: ${notSaved}`, problem: true };
  if (saving || (autosave && dirty)) return { status: "Saving…", problem: false };
  if (dirty) {
    return draftKept
      ? { status: "Unsaved changes kept in this browser", problem: false }
      : { status: "Unsaved changes could not be kept in this browser", problem: true };
  }
  return { status: savedAt ? `Saved ${time(savedAt)}` : "No unsaved changes", problem: false };
}
