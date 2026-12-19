/**
 * Module: hooks/useEditorDraft
 *
 * The browser draft of an editor that holds unsaved changes, without any automatic saving.
 *
 * Responsibilities:
 * - Keep the unsaved changes in this browser (`utils/editorDrafts`) while there are any, and remove the draft once
 *   nothing is unsaved.
 * - Say whether the draft could be kept, and warn before the tab closes only when it could not (`useUnsavedWarning`).
 *
 * Design decisions: `useEditorAutoSave` is this hook plus the Auto-save choice, so an editor that must not save by
 * itself (it publishes to every viewer, stores a version or writes many records) and one that may share one draft
 * behaviour. Restoring a draft is the editor's own step at load, with `readEditorDraft`, because what a restored draft
 * means differs by editor.
 *
 * Dependencies: `utils/editorDrafts`, `useAuth`.
 */
import { useEffect, useSyncExternalStore } from "react";

import { useAuth } from "../context/AuthContext";
import { editorDraftFailed, removeEditorDraft, subscribeEditorDrafts, writeEditorDraft } from "../utils/editorDrafts";
import { useLatest } from "./useLatest";
import { useUnsavedWarning } from "./useUnsavedWarning";

/**
 * @param draftKey Names the thing edited; `null` while it is loading or cannot be changed by the viewer.
 * @param value The content being edited.
 * @param baseVersion The stored version the changes were made against (0 for content that has no version).
 * @param signature The content as comparable text; a change rewrites the draft.
 * @param dirty Whether there are unsaved changes.
 * @returns Whether the draft could be kept in this browser.
 */
export function useEditorDraft<T>({
  draftKey, value, baseVersion, signature, dirty,
}: { draftKey: string | null; value: T | null; baseVersion: number; signature: string; dirty: boolean }): { draftKept: boolean } {
  const userId = useAuth().user?.id ?? "";
  const latestValue = useLatest(value);

  useEffect(() => {
    if (!userId || !draftKey || latestValue.current === null) return;
    if (dirty) writeEditorDraft(userId, draftKey, { baseVersion, value: latestValue.current });
    else removeEditorDraft(userId, draftKey);
  }, [userId, draftKey, baseVersion, signature, dirty, latestValue]);

  const failed = useSyncExternalStore(
    subscribeEditorDrafts, () => draftKey !== null && editorDraftFailed(userId, draftKey),
  );
  const draftKept = !failed;
  useUnsavedWarning(dirty && !draftKept);
  return { draftKept };
}
