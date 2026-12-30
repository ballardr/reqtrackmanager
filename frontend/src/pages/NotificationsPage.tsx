import { useMutation } from "../hooks/useMutation";
import { useState } from "react";

import { api } from "../api/client";
import type { Notification } from "../api/types";
import { FilterCheckbox, FilterPanel } from "../components/FilterPanel";
import { ListPageLayout } from "../components/ListPageLayout";
import { LoadMoreButton } from "../components/LoadMoreButton";
import { NotificationRow } from "../components/NotificationRow";
import { Spinner } from "../components/Spinner";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { t } from "../i18n/strings";
import { useResetOnChange } from "../hooks/useResetOnChange";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { useRestoredRowCount } from "../hooks/useListPosition";
import { useRequestSequence } from "../hooks/useRequestSequence";
import { useUrlFlag, useUrlText } from "../hooks/useUrlFilter";

const strings = t();

const PAGE_SIZE = 30;

/** Full notification history (C-N-02): searchable and lazy-loaded, beyond the header bell's dropdown. */
export function NotificationsPage() {
  const run = useMutation();
  const { showToast } = useToast();
  const [notifications, setNotifications] = useState<Notification[] | null>(null);
  const [total, setTotal] = useState(0);
  // Filters live in the URL so the list comes back as it was left after a visit to a notification's record.
  const [search, setSearch] = useUrlText("q");
  const [unreadOnly, setUnreadOnly] = useUrlFlag("unread");
  const limitFor = useRestoredRowCount(PAGE_SIZE);

  function listParams(offset: number): URLSearchParams {
    const params = new URLSearchParams({ limit: String(limitFor(offset)), offset: String(offset) });
    if (search) params.set("search", search);
    if (unreadOnly) params.set("unread_only", "true");
    return params;
  }

  // A slower answer to an earlier search never replaces a newer one.
  const beginLoad = useRequestSequence();

  async function load(offset: number, append: boolean) {
    const isLatest = beginLoad();
    const page = await api.getPage<Notification>(`/api/v1/notifications?${listParams(offset).toString()}`);
    if (!isLatest()) return;
    setNotifications((prev) => (append && prev ? [...prev, ...page.items] : page.items));
    setTotal(page.total);
  }

  useResetOnChange([search, unreadOnly], () => setNotifications(null));
  useLoadOnChange(() => load(0, false), [search, unreadOnly]);

  async function markRead(id: string) {
    if (!(await run(() => api.post(`/api/v1/notifications/${id}/read`), { failure: "Could not mark read." }))) return;
    setNotifications((prev) => (prev ? prev.map((n) => (n.id === id ? { ...n, read_at: new Date().toISOString() } : n)) : prev));
  }

  async function markAllRead() {
    try {
      await api.post("/api/v1/notifications/read-all");
      load(0, false);
      showToast(strings.notifications.markAllReadToast);
    } catch (err) {
      showToast(toErrorMessage(err, strings.common.error), "error");
    }
  }

  const unreadCount = notifications?.filter((n) => !n.read_at).length ?? 0;

  return (
    <div className="stack">
      <ListPageLayout
        ready={notifications !== null}
        loadedRows={notifications?.length}
        title={strings.notifications.title}
        actions={
          unreadCount > 0 && (
            <button className="btn btn-primary" onClick={markAllRead}>
              {strings.notifications.markAllRead}
            </button>
          )
        }
        filter={
          <FilterPanel sectionKey="notificationsFilters">
            <FilterCheckbox label={strings.notifications.unreadOnly} checked={unreadOnly} onChange={setUnreadOnly} />
          </FilterPanel>
        }
      >
        <div className="stack">
          <input
            className="input"
            style={{ maxWidth: 320 }}
            placeholder={strings.notifications.search}
            aria-label={strings.notifications.search}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />

          {!notifications && <Spinner />}
          {notifications && notifications.length === 0 && <p className="text-muted">{strings.notifications.empty}</p>}
          {notifications && notifications.length > 0 && (
            <div className="stack">
              {notifications.map((n) => (
                <NotificationRow key={n.id} notification={n} onOpen={() => { if (!n.read_at) void markRead(n.id); }} />
              ))}
            </div>
          )}
          {notifications && (
            <LoadMoreButton loaded={notifications.length} total={total} onClick={() => load(notifications.length, true)} />
          )}
        </div>
      </ListPageLayout>
    </div>
  );
}
