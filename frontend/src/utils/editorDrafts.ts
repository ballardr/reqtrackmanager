/**
 * Module: utils/editorDrafts
 *
 * Unsaved work of an editor, kept in this browser so that a reload, a closed tab or an expired session does not lose it.
 *
 * Responsibilities: read, write and remove one draft, remove every draft (`clearEditorDrafts`, at sign-out), and say
 * whether the last write of a draft failed (`editorDraftFailed`, with `subscribeEditorDrafts`).
 *
 * Design decisions:
 * - A draft belongs to one person and one thing edited, and records the version it was made against, so that a draft
 *   behind the stored version is never saved over it.
 * - Sign out removes every draft in the browser, whoever made it, so a shared computer keeps none (confidentiality).
 * - Storage that is full or blocked is reported, never thrown.
 *
 * Dependencies: `localStorage`.
 */
const PREFIX = "reqtrack.editorDraft.";

export interface EditorDraft<T> {
  /** The stored version the edits were made against. */
  baseVersion: number;
  value: T;
}

const failed = new Set<string>();
const listeners = new Set<() => void>();

const storageKey = (userId: string, key: string) => `${PREFIX}${userId}.${key}`;

function setFailed(name: string, value: boolean): void {
  if (failed.has(name) === value) return;
  if (value) failed.add(name);
  else failed.delete(name);
  listeners.forEach((listener) => listener());
}

/** @returns A function that stops the calls to `listener`. */
export function subscribeEditorDrafts(listener: () => void): () => void {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

/** @returns Whether the last write of this draft did not reach the storage. */
export function editorDraftFailed(userId: string, key: string): boolean {
  return failed.has(storageKey(userId, key));
}

/**
 * @param isValue Says whether what was stored still has the shape the editor reads.
 * @returns The draft, or `null` when there is none that can be read.
 */
export function readEditorDraft<T>(userId: string, key: string, isValue: (value: unknown) => value is T): EditorDraft<T> | null {
  try {
    const text = window.localStorage.getItem(storageKey(userId, key));
    if (!text) return null;
    const parsed = JSON.parse(text) as { baseVersion?: unknown; value?: unknown };
    if (typeof parsed.baseVersion !== "number" || !isValue(parsed.value)) return null;
    return { baseVersion: parsed.baseVersion, value: parsed.value };
  } catch {
    return null;
  }
}

/**
 * @param text Stored content as text.
 * @returns A number standing for it, kept with a draft in the place of a version for content that has none, so a draft made
 *   against content that has since changed is recognised.
 */
export function draftFingerprint(text: string): number {
  let hash = 5381;
  for (let i = 0; i < text.length; i += 1) hash = ((hash * 33) ^ text.charCodeAt(i)) >>> 0;
  return hash;
}

export function writeEditorDraft<T>(userId: string, key: string, draft: EditorDraft<T>): void {
  const name = storageKey(userId, key);
  try {
    window.localStorage.setItem(name, JSON.stringify(draft));
    setFailed(name, false);
  } catch {
    setFailed(name, true);
  }
}

export function removeEditorDraft(userId: string, key: string): void {
  const name = storageKey(userId, key);
  try {
    window.localStorage.removeItem(name);
  } catch {
    // Storage that cannot be reached holds no draft to remove.
  }
  setFailed(name, false);
}

export function clearEditorDrafts(): void {
  try {
    const names = Array.from({ length: window.localStorage.length }, (_, index) => window.localStorage.key(index));
    names.forEach((name) => { if (name?.startsWith(PREFIX)) window.localStorage.removeItem(name); });
  } catch {
    // Storage that cannot be reached holds no drafts to remove.
  }
  failed.clear();
  listeners.forEach((listener) => listener());
}
