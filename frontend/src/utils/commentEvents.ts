/**
 * Module: utils/commentEvents
 *
 * A one-way signal that a comment was posted on the page, so a part of the page that depends on the server's reaction
 * to a first comment (the record's Watching tab: a first comment subscribes its author) reads it again. The thread
 * announces; the Watching tab listens (`hooks/useRecordWatching`). Listeners are in memory, one set per page load, as
 * `refreshProjectEnabledModules` does for module state.
 */

const listeners = new Set<() => void>();

/** Tells every listener that a comment was posted. Call after the server accepted it. */
export function announceCommentPosted(): void {
  listeners.forEach((listener) => listener());
}

/**
 * @param listener Called after each announcement.
 * @returns A function that removes the listener.
 */
export function onCommentPosted(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}
