/**
 * Module: hooks/useConfigurationLocks
 *
 * The project settings a governance profile locks, for the screen that edits one: it finds the lock of a setting and says
 * which profile holds it.
 *
 * Design decisions: until the locks are read, and when they cannot be read, nothing is locked; the server refuses a change
 * that breaks a lock, so a screen that cannot read them still never saves a value the profile forbids.
 *
 * Dependencies: `api/configurationLocks`.
 */
import { useCallback, useState } from "react";

import { configurationLocksApi, type ConfigurationLocksApi, type LockedSetting } from "../api/configurationLocks";
import { useLoadOnChange } from "./useLoadOnChange";

export interface ConfigurationLocks {
  /** The lock on a setting, `undefined` when it is not locked. */
  lockOf: (settingKey: string) => LockedSetting | undefined;
  /** Reads the locks again, after a change that can alter them. */
  reload: () => Promise<void>;
}

/**
 * @param projectId The project, or `null` on a screen that has none (nothing is read).
 * @param api The calls (the live ones by default).
 */
export function useConfigurationLocks(projectId: string | null, api: ConfigurationLocksApi = configurationLocksApi): ConfigurationLocks {
  const [locks, setLocks] = useState<LockedSetting[]>([]);

  const reload = useCallback(async () => {
    if (!projectId) return;
    try {
      const read = await api.get(projectId);
      setLocks(Array.isArray(read) ? read : []);
    } catch {
      setLocks([]);
    }
  }, [api, projectId]);
  useLoadOnChange(reload, [api, projectId]);

  const lockOf = useCallback((settingKey: string) => locks.find((lock) => lock.key === settingKey), [locks]);
  return { lockOf, reload };
}
