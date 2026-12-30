/**
 * Module: components/NotificationRow
 *
 * One notification as a card, shared by the header bell's list and the Notifications page.
 *
 * Design decisions: the title is a real link stretched over the card, so a notification opens from the keyboard, is
 * announced as a link and can be opened in a new tab, while a press anywhere on the card still opens it.
 * Dependencies: `notificationOpenPath`, the address every notification opens through.
 */
import { Link } from "react-router-dom";

import type { Notification } from "../api/types";
import { notificationOpenPath } from "../modules/notificationTargets";

/**
 * A notification's title, text and time.
 *
 * @param notification The notification to show; an unread one has a bold title, a read one is dimmed.
 * @param onOpen Called when the notification is opened, before the page changes.
 */
export function NotificationRow({ notification, onOpen }: { notification: Notification; onOpen: () => void }) {
  const read = Boolean(notification.read_at);
  return (
    <div className="card stat-linked" style={{ opacity: read ? 0.7 : 1 }}>
      <Link to={notificationOpenPath(notification)} className="stat-link" style={{ fontWeight: read ? 400 : 700 }} onClick={onOpen}>
        {notification.title}
      </Link>
      {notification.body && <div className="text-muted" style={{ fontSize: "0.85rem" }}>{notification.body}</div>}
      <div className="text-muted" style={{ fontSize: "0.75rem" }}>{new Date(notification.created_at).toLocaleString()}</div>
    </div>
  );
}
