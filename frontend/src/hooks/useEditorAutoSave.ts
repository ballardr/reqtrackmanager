/**
 * Module: hooks/useEditorAutoSave
 *
 * Automatic saving of an editor that holds its changes until they are stored, and the browser draft behind it.
 *
 * Responsibilities:
 * - The person's Auto-save choice, one for every editor that uses this hook, on until they change it.
 * - Keep unsaved changes as a browser draft (`utils/editorDrafts`) and remove it once nothing is unsaved.
 * - With Auto-save on, save once editing pauses, and save what is waiting when the editor is left.
 *
 * Design decisions:
 * - The caller says when saving must wait (`paused`): a newer version on the server, a question that needs the person's
 *   answer, or content the server has refused. The draft is kept meanwhile.
 *
 * Dependencies: `utils/editorDrafts`, `useUiPreference`, `useAuth`.
 */
import { useEffect, useSyncExternalStore } from "react";

import { useAuth } from "../context/AuthContext";
import { editorDraftFailed, removeEditorDraft, subscribeEditorDrafts, writeEditorDraft } from "../utils/editorDrafts";
import { useLatest } from "./useLatest";
import { useUiPreference } from "./useUiPreference";

export const AUTOSAVE_PREFERENCE = "editor-autosave";

/** How long editing must pause before an automatic save, so a run of changes is one version. */
export const AUTOSAVE_DELAY_MS = 3000;

/**
 * @param draftKey Names the thing edited; `null` while it is loading or cannot be changed by the viewer.
 * @param value The content being edited.
 * @param baseVersion The stored version the changes were made against.
 * @param signature The content as comparable text; a change restarts the pause.
 * @param dirty Whether there are unsaved changes.
 * @param paused Whether automatic saving must wait.
 * @param saving Whether a save is under way.
 * @param onSave Stores the changes; resolves to whether they were stored.
 * @param delayMs The pause, in milliseconds.
 * @returns The choice, a setter, and whether the browser draft could be kept.
 */
export function useEditorAutoSave<T>({
  draftKey, value, baseVersion, signature, dirty, paused, saving, onSave, delayMs = AUTOSAVE_DELAY_MS,
}: {
  draftKey: string | null;
  value: T | null;
  baseVersion: number;
  signature: string;
  dirty: boolean;
  paused: boolean;
  saving: boolean;
  onSave: () => Promise<boolean>;
  delayMs?: number;
}): { autosave: boolean; setAutosave: (next: boolean) => void; draftKept: boolean } {
  const userId = useAuth().user?.id ?? "";
  const [autosave, setAutosave] = useUiPreference<boolean>(AUTOSAVE_PREFERENCE, true);
  const latestValue = useLatest(value);
  const latest = useLatest({ draftKey, userId, due: autosave && dirty && !paused && !saving, onSave });

  useEffect(() => {
    if (!userId || !draftKey || latestValue.current === null) return;
    if (dirty) writeEditorDraft(userId, draftKey, { baseVersion, value: latestValue.current });
    else removeEditorDraft(userId, draftKey);
  }, [userId, draftKey, baseVersion, signature, dirty, latestValue]);

  useEffect(() => {
    if (!autosave || !dirty || paused || saving || !draftKey) return;
    const timer = setTimeout(() => { void latest.current.onSave(); }, delayMs);
    return () => clearTimeout(timer);
  }, [autosave, dirty, paused, saving, draftKey, signature, delayMs, latest]);

  // Leaving the editor inside the pause stores what is waiting; the draft goes only once it has been stored.
  useEffect(() => () => {
    const { due, onSave: save, userId: user, draftKey: key } = latest.current;
    if (!due || !key) return;
    void save().then((stored) => { if (stored) removeEditorDraft(user, key); });
  }, [latest]);

  const failed = useSyncExternalStore(
    subscribeEditorDrafts, () => draftKey !== null && editorDraftFailed(userId, draftKey),
  );
  return { autosave, setAutosave, draftKept: !failed };
}
