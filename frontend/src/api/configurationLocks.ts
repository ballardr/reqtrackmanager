/**
 * Module: api/configurationLocks
 *
 * The project settings a governance profile locks (`GET /projects/{id}/configuration-locks`), so a screen that edits one
 * can show the field as unavailable with the profile that holds it.
 *
 * {@link ConfigurationLocksApi} is injectable so stories stay off the network.
 */
import { api } from "./client";

/** A setting a governance profile locks in a project. */
export interface LockedSetting {
  /** The setting's registry key (`workflow_capture:content_rule`). */
  key: string;
  /** The setting's display name. */
  name: string;
  /** The profiles that lock it. */
  sources: string[];
  /** The value that must be held, in words. */
  required: string;
  /** The value that must be held: text, a list of text or a mapping of text. */
  value: string | string[] | Record<string, string> | null;
}

export interface ConfigurationLocksApi {
  /** The settings locked in the project. */
  get: (projectId: string) => Promise<LockedSetting[]>;
}

export const configurationLocksApi: ConfigurationLocksApi = {
  get: (projectId) => api.get<LockedSetting[]>(`/api/v1/projects/${projectId}/configuration-locks`),
};

/**
 * @param lock A locked setting, or `undefined` when the setting is not locked.
 * @returns The keys of a mapping setting the lock holds (empty for a setting that is not a mapping, which a lock holds whole).
 */
export function lockedEntryKeys(lock: LockedSetting | undefined): Set<string> {
  const value = lock?.value;
  return value !== null && value !== undefined && typeof value === "object" && !Array.isArray(value) ? new Set(Object.keys(value)) : new Set();
}
