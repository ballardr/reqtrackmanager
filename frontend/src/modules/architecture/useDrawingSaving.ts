/**
 * Module: modules/architecture/useDrawingSaving
 *
 * How the layout edits of a block diagram or a state machine diagram are stored: by Save, or automatically once editing
 * pauses, with the browser draft behind it.
 *
 * Responsibilities:
 * - Run a save and report it: a toast for Save, the status line for an automatic save.
 * - Say, in one sentence, where the work is (`status`).
 * - Ask the browser before it closes only when the draft could not be kept (`useEditorDraft` does it).
 *
 * Design decisions:
 * - One hook for both editors: each gives its signature, version and `save`, so the two cannot drift.
 * - Content the server refused is not sent again until it changes, and nothing is sent automatically while the stored
 *   diagram is newer.
 *
 * Dependencies: `hooks/useEditorAutoSave`, `utils/editorStatus`.
 */
import { useState } from "react";

import { useToast } from "../../context/ToastContext";
import { useEditorAutoSave } from "../../hooks/useEditorAutoSave";
import { saveStatusLine } from "../../utils/editorStatus";

/** What a diagram editor gives for its layout to be saved automatically. */
export interface SavableDrawing<T> {
  /** The layout being edited. */
  layout: T;
  /** What a save would send, as text. */
  signature: string;
  dirty: boolean;
  saving: boolean;
  /** The stored diagram is newer than the one being edited. */
  conflict: boolean;
  /** The last refusal from a store call that is not a conflict. */
  saveError: string | null;
  /** The stored version the layout was edited against. */
  baseVersion: number;
  /** Names the browser draft; null while loading or when the diagram cannot be changed. */
  draftKey: string | null;
  /** Stores the layout; resolves true when stored. */
  save: () => Promise<boolean>;
}

export interface DrawingSaving {
  autosave: boolean;
  setAutosave: (next: boolean) => void;
  /** One sentence saying where the work is. */
  status: string;
  /** The status reports something not saved that needs attention. */
  problem: boolean;
  /** Stores the layout now and says so in a toast. */
  saveNow: () => Promise<boolean>;
}

/**
 * @param editor The diagram editor.
 * @param savedMessage The toast for a Save that stored the layout.
 * @param delayMs The pause before an automatic save (stories shorten it).
 */
export function useDrawingSaving<T>(editor: SavableDrawing<T>, savedMessage: string, delayMs?: number): DrawingSaving {
  const { showToast } = useToast();
  const { signature, dirty, saving, conflict, saveError } = editor;
  const [refusedSignature, setRefusedSignature] = useState<string | null>(null);
  const [savedAt, setSavedAt] = useState<Date | null>(null);
  const refused = refusedSignature === signature;

  async function run(automatic: boolean): Promise<boolean> {
    const sent = signature;
    setRefusedSignature(null);
    const stored = await editor.save();
    if (stored) {
      setSavedAt(new Date());
      if (!automatic) showToast(savedMessage);
    } else {
      setRefusedSignature(sent);
    }
    return stored;
  }

  const { autosave, setAutosave, draftKept } = useEditorAutoSave({
    draftKey: editor.draftKey, value: editor.layout, baseVersion: editor.baseVersion, signature, dirty, saving, delayMs,
    paused: conflict || refused,
    onSave: () => run(true),
  });

  const notSaved = conflict ? "the diagram was changed by someone else"
    : refused ? (saveError ?? "the changes were refused") : null;
  const { status, problem } = saveStatusLine({ notSaved, saving, autosave, dirty, draftKept, savedAt });

  return { autosave, setAutosave, status, problem, saveNow: () => run(false) };
}
