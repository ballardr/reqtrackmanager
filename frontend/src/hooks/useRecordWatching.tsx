/**
 * Module: hooks/useRecordWatching
 *
 * The "Watching" tab of any record's detail page, built by `DetailLayout` for every page that passes `record`. It loads
 * the caller's subscription (`{record}/subscription`: whether they follow it, whether they may manage other watchers,
 * the project's organisation) and the watchers (`useWatchers`), and offers Subscribe or Unsubscribe to everyone who can
 * open the record. The label carries the count, so who is watching is visible before the tab is opened.
 *
 * It reads the state again after the thread posts a comment (`utils/commentEvents`), because a first comment subscribes
 * its author.
 *
 * The tab is absent only until the subscription state has loaded (and when it cannot be read).
 */
import { useCallback, useEffect, useState } from "react";

import { api } from "../api/client";
import type { DetailAsideTab } from "../components/DetailLayout";
import { WatchingPanel } from "../components/WatchingPanel";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { t } from "../i18n/strings";
import { onCommentPosted } from "../utils/commentEvents";
import { useWatchers } from "./useWatchers";

const strings = t();
const WATCHING_TAB_KEY = "watching";

/** The record whose watchers the tab shows: a project's record, or one the organisation owns (no project). */
export interface WatchingTarget {
  artefactType: string;
  artefactId: string;
  projectId?: string;
  organizationId?: string;
}

/** The record's API address, under its project or, for a record the organisation owns, under the organisation. */
function recordPathOf(target: WatchingTarget): string | undefined {
  const root = target.projectId ? `/api/v1/projects/${target.projectId}` : target.organizationId ? `/api/v1/orgs/${target.organizationId}` : null;
  return root ? `${root}/artefacts/${target.artefactType}/${target.artefactId}` : undefined;
}

/** The caller's relation to one record's watchers, as the API states it. */
interface RecordSubscription {
  subscribed: boolean;
  can_manage_watchers: boolean;
  organization_id: string;
}

/**
 * @param record The page's record (in a project, or owned by the organisation); undefined builds nothing.
 * @param refreshKey Loads the state again when it changes (the record's own `is_subscribed`, for a page whose header
 *   menu also subscribes).
 * @param onSubscriptionChange Called after the tab subscribes or unsubscribes the caller, so a page showing the same
 *   fact elsewhere can reload.
 * @returns The tab for `DetailLayout`'s aside, or null while it is not ready.
 */
export function useRecordWatching(
  record: WatchingTarget | undefined, refreshKey?: unknown, onSubscriptionChange?: () => void,
): DetailAsideTab | null {
  const { showToast } = useToast();
  const recordPath = record ? recordPathOf(record) : undefined;
  const [state, setState] = useState<RecordSubscription | null>(null);
  const [version, setVersion] = useState(0);
  const watchers = useWatchers(recordPath, `${String(refreshKey)}:${version}`);

  useEffect(() => {
    if (!recordPath) return;
    let active = true;
    api.get<RecordSubscription>(`${recordPath}/subscription`).then((next) => active && setState(next)).catch(() => active && setState(null));
    return () => {
      active = false;
    };
  }, [recordPath, refreshKey, version]);

  // A first comment subscribes its author on the server, so a posted comment reads the state again.
  useEffect(() => onCommentPosted(() => setVersion((current) => current + 1)), []);

  const toggle = useCallback(async () => {
    if (!recordPath || !state) return;
    try {
      if (state.subscribed) await api.delete(`${recordPath}/subscription`);
      else await api.put(`${recordPath}/subscription`);
      setVersion((current) => current + 1);
      showToast(state.subscribed ? strings.watchers.unsubscribed : strings.watchers.subscribed);
      onSubscriptionChange?.();
    } catch (err) {
      showToast(toErrorMessage(err, strings.watchers.subscriptionFailed), "error");
    }
  }, [recordPath, state, showToast, onSubscriptionChange]);

  if (!record || !state || watchers.watchers === null) return null;
  const count = watchers.watchers.length;
  return {
    key: WATCHING_TAB_KEY,
    label: count > 0 ? `${strings.watchers.title} (${count})` : strings.watchers.title,
    content: (
      <WatchingPanel
        state={watchers} organizationId={state.organization_id} projectId={record.projectId}
        canManage={state.can_manage_watchers} subscribed={state.subscribed} onToggleSubscription={toggle}
      />
    ),
  };
}
