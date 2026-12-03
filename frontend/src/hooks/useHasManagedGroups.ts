/**
 * Module: hooks/useHasManagedGroups
 *
 * Whether the signed-in person manages at least one group, so the "Groups I manage" navigation entry is shown only to
 * a manager. Reads the managed groups of each of the person's organisations on sign-in and every two minutes.
 *
 * Design decisions: unknown counts as "manages nothing", so the entry never appears and disappears; a failed read keeps
 * the last known answer. The interval is longer than the reviews-due poll because the read covers every organisation
 * of the person and an appointment is rare. The page stays reachable by its address whatever this returns.
 */
import { useState } from "react";

import { groupManagersApi, type GroupManagersApi } from "../api/groupManagers";
import { useLoadOnChange } from "./useLoadOnChange";

const REFRESH_INTERVAL_MS = 120_000;

/**
 * @param enabled False while nobody is signed in, so no request is made.
 * @param api The calls (the live ones by default).
 * @returns True once the server reports at least one group the current person manages.
 */
export function useHasManagedGroups(enabled: boolean, api: GroupManagersApi = groupManagersApi): boolean {
  const [hasGroups, setHasGroups] = useState(false);

  useLoadOnChange(async () => {
    if (!enabled) return;
    try {
      const { groups } = await api.managedGroups();
      setHasGroups(groups.length > 0);
    } catch {
      // Keep the last known answer; the page itself shows any real error.
    }
  }, [enabled], { intervalMs: REFRESH_INTERVAL_MS });

  return enabled && hasGroups;
}
