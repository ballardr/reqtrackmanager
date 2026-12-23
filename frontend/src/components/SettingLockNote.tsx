/**
 * Module: components/SettingLockNote
 *
 * The note shown where a setting is locked by a governance profile: a padlock, the profile that holds the lock and the value
 * it requires, so a field that is unavailable says why.
 *
 * Responsibilities: draw one note for one locked setting; nothing when the setting is not locked.
 *
 * Design decisions: the reason stays visible because a person who cannot change a field needs it to act (ask the profile's
 * owner), which the style guide allows; the field itself is made unavailable by the caller.
 *
 * Dependencies: `api/configurationLocks`, `lucide-react`.
 */
import { Lock } from "lucide-react";

import type { LockedSetting } from "../api/configurationLocks";

/**
 * @param lock The setting's lock, `undefined` when it is not locked (nothing is drawn).
 */
export function SettingLockNote({ lock }: { lock: LockedSetting | undefined }) {
  if (!lock) return null;
  const by = lock.sources.map((name) => `“${name}”`).join(", ");
  return (
    <p className="text-muted setting-lock-note" role="note" data-stress-row style={{ margin: 0, display: "flex", gap: "var(--space-2)", alignItems: "flex-start" }}>
      <Lock size={14} aria-hidden="true" style={{ flex: "none", marginTop: "0.2em" }} />
      <span style={{ minWidth: 0, overflowWrap: "anywhere" }}>
        {lock.name} is locked by {by}, which requires {lock.required}. An organisation administrator can change the profile.
      </span>
    </p>
  );
}
