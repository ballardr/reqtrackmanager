/**
 * Module: api/recordChanges
 *
 * One signal that something about how records relate has changed (a link added, removed or confirmed, an exception
 * decided), so views computed from those relations (an orphan badge, a status card) read again without the page that
 * made the change knowing which of them exist.
 *
 * Design decisions: a single version number rather than per-record events, because a link touches two records and a
 * computed status can depend on records further away; re-reading is cheap compared with showing a stale answer.
 */
import { useSyncExternalStore } from "react";

let version = 0;
const listeners = new Set<() => void>();

/** Tells every subscriber that relations between records changed. */
export function notifyRecordRelationsChanged(): void {
  version += 1;
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** A number that grows with each change; list it among an effect's dependencies to read again. */
export function useRecordRelationsVersion(): number {
  return useSyncExternalStore(subscribe, () => version);
}
