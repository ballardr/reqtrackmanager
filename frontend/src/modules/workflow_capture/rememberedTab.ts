/**
 * Module: modules/workflow_capture/rememberedTab
 *
 * Remembers, per signed-in person and per workflow, the tab the person last opened on the workflow page, so the page
 * reopens on it.
 *
 * Design decisions: a per-viewer convenience kept in the browser's `localStorage` and never sent to the server. Every
 * storage call is wrapped; blocked or full storage falls back to a module-level copy that lasts until the page is
 * reloaded. The key holds the user id, so two people sharing a browser keep their own tabs.
 */

const KEY_PREFIX = "reqtrack.workflowTab";

/** The same choices in memory: the fallback when storage is blocked or full. */
const inMemory = new Map<string, string>();

const storageKey = (userId: string, workflowId: string) => `${KEY_PREFIX}.${userId}.${workflowId}`;

/**
 * @param userId The signed-in person.
 * @param workflowId The workflow whose page is opened.
 * @returns The tab key last opened, or null when none was remembered.
 */
export function readRememberedTab(userId: string, workflowId: string): string | null {
  const key = storageKey(userId, workflowId);
  try {
    const stored = localStorage.getItem(key);
    if (stored !== null) return stored;
  } catch {
    // Storage can be blocked; fall back to this page's copy.
  }
  return inMemory.get(key) ?? null;
}

/**
 * Stores the tab last opened; storage that is blocked or full is ignored.
 *
 * @param userId The signed-in person.
 * @param workflowId The workflow whose page is open.
 * @param tab The tab key to remember.
 */
export function writeRememberedTab(userId: string, workflowId: string, tab: string): void {
  const key = storageKey(userId, workflowId);
  inMemory.set(key, tab);
  try {
    localStorage.setItem(key, tab);
  } catch {
    // Storage can be blocked; the in-memory copy keeps the choice until reload.
  }
}

/** Forgets every remembered tab (for tests and stories, which share one store). */
export function clearRememberedTabs(): void {
  inMemory.clear();
  try {
    for (const key of Object.keys(localStorage)) {
      if (key.startsWith(`${KEY_PREFIX}.`)) localStorage.removeItem(key);
    }
  } catch {
    // Nothing stored if storage is blocked.
  }
}
