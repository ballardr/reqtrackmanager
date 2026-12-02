/**
 * Module: modules/compliance/useComplianceNavVisibility
 *
 * Whether the current user sees the top-level "Compliance Standards" nav-rail tab, from the compliance module's own
 * `GET /api/v1/compliance/nav-visibility`, so the decision stays in this module and not in core `/auth/me/memberships`.
 *
 * A module-level external store (`useSyncExternalStore`), not a Provider: the only reader is a compliance-owned
 * component registered through `module.ts`'s `globalNavItems`, and `Layout.tsx` has no tree position to mount one at.
 * The cached answer names the user it is for and is never returned for anyone else, so a different user reads "not
 * loaded" until their own answer arrives; ending the session empties it (`api/sessionCaches`).
 * `refreshComplianceNavVisibility()` refetches and notifies subscribers; compliance-owned pages call it after an action
 * that can flip visibility (first standard created, standard archived). Core pages cannot call it without importing
 * this module, so visibility there converges on the next full page load (see docs/decisions.md).
 */
import { useEffect, useSyncExternalStore } from "react";

import { onSessionEnd } from "../../api/sessionCaches";
import { useAuth } from "../../context/AuthContext";
import * as complianceApi from "./api";

interface Snapshot extends complianceApi.ComplianceNavVisibility {
  /** False until the first answer for the current user arrives (a failed request counts as an answer). */
  loaded: boolean;
  /** Whose answer this is. */
  userId: string | null;
}

const NOT_LOADED: Snapshot = { visible: false, status_organization_ids: [], loaded: false, userId: null };
let cached: Snapshot = NOT_LOADED;
let fetchInFlightForUserId: string | null = null;
/** Counts requests, so only the latest one's answer is kept. */
let latestRequest = 0;
const listeners = new Set<() => void>();

function notify(): void {
  for (const listener of listeners) listener();
}

function fetchFor(userId: string): void {
  fetchInFlightForUserId = userId;
  const request = ++latestRequest;
  complianceApi
    .getNavVisibility()
    .then(
      (r): Snapshot => ({ ...r, loaded: true, userId }),
      (): Snapshot => ({ ...NOT_LOADED, loaded: true, userId }),
    )
    .then((answer) => {
      if (request !== latestRequest) return;
      cached = answer;
      fetchInFlightForUserId = null;
      notify();
    });
}

function ensureFetchedFor(userId: string | null): void {
  if (userId === null || cached.userId === userId || fetchInFlightForUserId === userId) return;
  fetchFor(userId);
}

onSessionEnd(() => {
  latestRequest += 1;
  fetchInFlightForUserId = null;
  cached = NOT_LOADED;
  notify();
});

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function getSnapshot(): Snapshot {
  return cached;
}

/** Forces a refetch for the current session's user and notifies every
 * subscriber once it resolves — see this module's own docstring for the
 * known call sites and why some plausible ones are deliberately absent. */
export function refreshComplianceNavVisibility(): void {
  if (cached.userId === null) return;
  fetchFor(cached.userId);
}

function useCachedVisibility(): Snapshot {
  const { user } = useAuth();
  const userId = user?.id ?? null;
  // Fetched in an effect, not during render: the fetch is a side effect and `getSnapshot` must stay pure.
  // `ensureFetchedFor`'s guards make a call on every `userId` change safe.
  useEffect(() => {
    ensureFetchedFor(userId);
  }, [userId]);
  const snapshot = useSyncExternalStore(subscribe, getSnapshot);
  return snapshot.userId === userId ? snapshot : NOT_LOADED;
}

/** Whether the current user sees the "Compliance Standards" nav entry (and so the page's Standards tab). */
export function useComplianceNavVisibility(): boolean {
  return useCachedVisibility().visible;
}

/**
 * The organisations where the current user may read the organisation-wide status views (the Standards page's By
 * standard and Outstanding tabs).
 *
 * @returns `ids`: empty while loading and for a person who can only read standards; `loaded`: whether the answer is in.
 */
export function useComplianceStatusOrganizations(): { ids: readonly string[]; loaded: boolean } {
  const { status_organization_ids: ids, loaded } = useCachedVisibility();
  return { ids, loaded };
}
