/**
 * Module: api/sessionCaches
 *
 * Signing out does not reload the page, so anything a module keeps outside React state would be shown to whoever signs
 * in next in the same tab. Every module-level cache of data read from the server registers here and is emptied when
 * the session ends (`setAuthToken(null)`: sign-out, and a session the server refuses).
 *
 * A cache that fills itself from a request also drops the answer of a request made before it was emptied.
 */
const clears = new Set<() => void>();

/**
 * @param clear Empties one cache; called each time a session ends.
 */
export function onSessionEnd(clear: () => void): void {
  clears.add(clear);
}

/** Empties every registered cache. */
export function clearSessionCaches(): void {
  for (const clear of clears) clear();
}
