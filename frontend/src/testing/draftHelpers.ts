/**
 * Module: testing/draftHelpers
 *
 * Story helper: reads the browser draft an editor kept for the story's signed-in user (`withEditorChoices`), whatever its shape.
 */
import { readEditorDraft, type EditorDraft } from "../utils/editorDrafts";

/** The user `withEditorChoices` signs in. */
export const STORY_USER_ID = "user-1";

/**
 * @param key The draft's key.
 * @returns The draft the editor kept, or null when there is none.
 */
export function keptDraft(key: string): EditorDraft<unknown> | null {
  return readEditorDraft(STORY_USER_ID, key, (value: unknown): value is unknown => value !== undefined);
}
