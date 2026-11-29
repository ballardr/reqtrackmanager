/**
 * Module: hooks/useOpenFolders
 *
 * The folders a person left open in one folder list, kept in their `ui_preferences` (an object of folder ids by list),
 * so the report chooser and the report setup list each reopen as they were left.
 *
 * Design decisions:
 * - A list is remembered per project, and the preference bag has a size limit shared with every other preference, so the
 *   ids kept across all lists are bounded and the lists changed longest ago are forgotten first.
 */
import { useMemo } from "react";

import { useUiPreference } from "./useUiPreference";

const OPEN_FOLDERS_KEY = "report_picker_folders";
export const MAX_OPEN_FOLDERS = 100;
export const MAX_REMEMBERED_FOLDERS = 200;

/**
 * @param saved The open folder ids of every list, in the order the lists were last changed.
 * @param listId The list that has changed.
 * @param ids Its open folder ids, oldest first.
 * @returns The lists to store: `listId` last and holding at most `MAX_OPEN_FOLDERS`, and at most
 *   `MAX_REMEMBERED_FOLDERS` ids in all. A list with nothing open is dropped.
 */
export function rememberFolders(saved: Record<string, string[]>, listId: string, ids: string[]): Record<string, string[]> {
  const changed: [string, string[]] = [listId, ids.slice(-MAX_OPEN_FOLDERS)];
  const others = Object.entries(saved).filter(([key, value]) => key !== listId && Array.isArray(value));
  const kept: [string, string[]][] = [];
  let total = 0;
  for (const [key, value] of [changed, ...others.reverse()]) {
    if (value.length === 0) continue;
    total += value.length;
    if (total > MAX_REMEMBERED_FOLDERS) break;
    kept.unshift([key, value]);
  }
  return Object.fromEntries(kept);
}

/**
 * @param listId Names the list, so each remembers its own folders (the chooser's `pickerId`, the setup list's scope).
 * @returns The open folder ids and a setter for one folder's state. A value that is not a list of ids reads as none.
 */
export function useOpenFolders(listId: string): [Set<string>, (id: string, open: boolean) => void] {
  const [saved, setSaved] = useUiPreference<Record<string, string[]>>(OPEN_FOLDERS_KEY, {});
  const stored = saved[listId];
  const open = useMemo(() => new Set(Array.isArray(stored) ? stored.filter((id) => typeof id === "string") : []), [stored]);
  function setOpen(id: string, isOpen: boolean) {
    const next = new Set(open);
    if (isOpen) next.add(id);
    else next.delete(id);
    setSaved(rememberFolders(saved, listId, [...next]));
  }
  return [open, setOpen];
}
