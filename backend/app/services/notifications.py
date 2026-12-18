"""
Module: services.notifications

Creates in-app notifications (C-N-01, C-N-02) and, depending on the
recipient's per-type preference (C-N-04) and email digest mode (C-N-05),
sends them by email straight away or leaves them for the daily digest batch.

Design decisions:
- An immediate email is sent after the notification is committed, off the request (`services.after_commit`): a slow or
  unreachable mail server delays no response and holds no lock, and nothing is emailed about a change that was not
  stored. `emailed_at` is set once the relay has accepted the message; a failure leaves it empty.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import SessionLocal
from app.models.notification import DigestMode, Notification, NotificationPreference, NotificationType
from app.models.project import Project
from app.models.user import User
from app.modules.registry import get_all_notification_types
from app.security import create_email_unsubscribe_token
from app.services import after_commit
from app.services.email import EmailDeliveryDisabled, send_email, send_email_async
from app.services.email_branding import resolve_email_branding
from app.services.email_templates import render_email
from app.services.service_users import can_receive_email

DIGEST_INTERVAL_SECONDS = 24 * 60 * 60

settings = get_settings()


def _unsubscribe_url(user_id: UUID) -> str:
    token = create_email_unsubscribe_token(str(user_id))
    return f"{settings.public_backend_url}/api/v1/notifications/unsubscribe?token={token}"


def _inline_logo(branding) -> dict[str, tuple[bytes, str]] | None:
    if branding.logo_bytes is None:
        return None
    return {"brand_logo": (branding.logo_bytes, branding.logo_content_type)}


def resolve_notification_type(notification_type: NotificationType | str) -> str:
    """Normalises a notification type to its stored string and checks it is
    registered (a core `NotificationType` or a module's declared kind).

    Args:
        notification_type: A core enum member or a plain key.

    Returns:
        The key to store.

    Raises:
        ValueError: If no core type or registered module declares it.
    """
    key = notification_type.value if isinstance(notification_type, NotificationType) else notification_type
    if key not in get_all_notification_types():
        raise ValueError(f"Unknown notification type {key!r}.")
    return key


def notification_url(notification_id: UUID) -> str:
    """The link an email carries for a notification: its detail route, which signs the person in if needed and
    opens the subject (`frontend/src/pages/NotificationOpenPage.tsx`). One route for every type, so no page address
    is copied onto the server."""
    return f"{settings.frontend_base_url}/notifications/{notification_id}"


def _get_preference(db: Session, user_id: UUID, notification_type: str) -> NotificationPreference | None:
    """Returns a user's stored UI/email preference for one notification
    type, or None if they've never set one (C-N-04)."""
    return db.scalar(
        select(NotificationPreference).where(
            NotificationPreference.user_id == user_id, NotificationPreference.type == notification_type
        )
    )


def notify(
    db: Session,
    user: User,
    *,
    notification_type: NotificationType | str,
    title: str,
    body: str = "",
    project_id: UUID | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    actor_id: UUID | None = None,
    organization_id: UUID | None = None,
) -> Notification | None:
    """Creates a notification for a user and, if appropriate, queues its email for after the commit.

    Args:
        db: An active database session (the row is added but the caller
            commits, consistent with the rest of the service layer).
        user: The recipient.
        notification_type: Which event this is (C-N-01): a core `NotificationType`
            or a key a module declared on `ModuleDefinition.notification_types`.
        title: Short notification title, shown in the UI and as the email subject.
        body: Longer description, shown in the UI and email body.
        project_id / entity_type / entity_id: Optional context for deep-linking.
        organization_id: The organisation, for a notification about a record the organisation owns (no project).
        actor_id: The user who performed the triggering action, if this
            notification is about a specific action someone took (as
            opposed to a system-generated event like a scheduled review
            reminder, which has no actor and always passes None). When
            `actor_id == user.id`, no notification is created — a user
            never needs to be told about their own action (e.g. approving
            their own change request, or a broadcast to "every project
            member" that happens to include the person who triggered it).
            Deliberately opt-in per call site rather than inferred, since a
            handful of notification types are exactly about the user's own
            action and must still fire even when they're also the actor —
            a security alert like "your password was changed" (must always
            reach the account owner, precisely so a change made by someone
            else with a stolen session is caught), and an invite-acceptance
            grant applied on login (the user's only way of discovering the
            new access, since login itself shows no other confirmation).

    Returns:
        The created Notification, or None if `actor_id` matched the
        recipient and the notification was suppressed instead.

    Raises:
        ValueError: If `notification_type` is not registered.
    """
    notification_type = resolve_notification_type(notification_type)
    if actor_id is not None and actor_id == user.id:
        return None

    pref = _get_preference(db, user.id, notification_type)
    email_enabled = pref.email_enabled if pref else True

    notification = Notification(
        id=uuid4(),
        user_id=user.id,
        type=notification_type,
        title=title,
        body=body,
        project_id=project_id,
        organization_id=organization_id,
        entity_type=entity_type,
        entity_id=entity_id,
        created_at=datetime.now(UTC),
    )
    # A UI opt-out still records the row (digest bookkeeping stays simple);
    # `routers.notifications.list_notifications` hides it at query time.
    db.add(notification)

    delivering = get_settings().email_delivery != "disabled"
    if delivering and email_enabled and user.email_digest_mode == DigestMode.INSTANT and can_receive_email(user):
        after_commit.defer(db, send_notification_email, notification.id)

    return notification


def send_notification_email(notification_id: UUID) -> None:
    """Emails one stored notification to its recipient and records when the relay accepted it.

    Reads and writes through its own sessions, and holds none while the message is sent.

    Args:
        notification_id: The notification. Nothing is sent when it no longer exists, has been emailed already or its
            recipient cannot receive email.

    Raises:
        Exception: Whatever composing or sending the message raises; `emailed_at` then stays empty.
    """
    with SessionLocal() as db:
        notification = db.get(Notification, notification_id)
        if notification is None or notification.emailed_at is not None:
            return
        user = db.get(User, notification.user_id)
        if user is None or not can_receive_email(user):
            return
        project = db.get(Project, notification.project_id) if notification.project_id is not None else None
        branding = resolve_email_branding(db, project.organization_id if project else notification.organization_id)
        address, title = user.email, notification.title
        html_body, text_body = render_email(
            "notification", branding=branding, unsubscribe_url=_unsubscribe_url(user.id),
            title=title, body_text=notification.body, cta_url=notification_url(notification.id),
        )
    try:
        send_email(address, title, text_body, html_body=html_body, inline_images=_inline_logo(branding))
    except EmailDeliveryDisabled:
        return
    with SessionLocal() as db:
        db.execute(update(Notification).where(Notification.id == notification_id).values(emailed_at=datetime.now(UTC)))
        db.commit()


def notify_server_admins(db: Session, *, notification_type: NotificationType | str, title: str, body: str = "") -> int:
    """Notifies every active server admin (in-app, and by email per their preferences).

    For deployment-level alerts that belong to no organisation or project (a full storage disk).
    Commits, so a caller in a background loop needs nothing further.

    Args:
        db: An active database session.
        notification_type: Which event this is (a registered type).
        title / body: The notification text.

    Returns:
        How many admins were notified.
    """
    admins = db.scalars(  # query-order-ok: each admin is notified independently
        select(User).where(User.is_server_admin.is_(True), User.is_active.is_(True), User.is_archived.is_(False))
    ).all()
    count = 0
    for admin in admins:
        if notify(db, admin, notification_type=notification_type, title=title, body=body) is not None:
            count += 1
    db.commit()
    return count


async def run_digest_loop() -> None:
    """Runs forever, sending the daily digest batch on a fixed interval.

    Consistent with the disk-usage monitor (services/disk_monitor.py): an
    in-process asyncio background task rather than a separate worker
    service. This is a fixed-interval loop, not aligned to a calendar time of day.
    """
    import asyncio
    import logging

    logger = logging.getLogger(__name__)
    while True:
        await asyncio.sleep(DIGEST_INTERVAL_SECONDS)
        db = SessionLocal()
        try:
            await send_daily_digests(db)
        except Exception:  # noqa: BLE001 - a digest failure must never crash the app
            logger.exception("Daily digest run failed")
        finally:
            db.close()


async def send_daily_digests(db: Session) -> None:
    """Batches un-emailed notifications for users on daily digest mode into one email each (C-N-05).

    Types the user has opted out of by email (`email_enabled` false) are left out.
    """
    users = db.scalars(select(User).where(User.email_digest_mode == DigestMode.DAILY)).all()  # query-order-ok: each user's digest is independent
    for user in users:
        if not can_receive_email(user):
            continue
        email_opted_out = select(NotificationPreference.type).where(
            NotificationPreference.user_id == user.id, NotificationPreference.email_enabled.is_(False)
        )
        pending = db.scalars(
            select(Notification).where(
                Notification.user_id == user.id, Notification.emailed_at.is_(None),
                Notification.type.not_in(email_opted_out),
            ).order_by(Notification.created_at, Notification.id)
        ).all()
        if not pending:
            continue
        # Always platform-branded, never a specific org's: a digest can
        # span notifications from multiple orgs, so there's no single
        # "right" org to brand it with (see services/email_templates.py).
        branding = resolve_email_branding(db, organization_id=None)
        items = [{"title": n.title, "body": n.body, "url": notification_url(n.id)} for n in pending]
        cta_url = f"{settings.frontend_base_url}/notifications"
        html_body, text_body = render_email(
            "digest", branding=branding, unsubscribe_url=_unsubscribe_url(user.id), items=items, cta_url=cta_url,
        )
        await send_email_async(
            user.email, f"ReqTrackManager: {len(pending)} new notifications", text_body,
            html_body=html_body, inline_images=_inline_logo(branding),
        )
        now = datetime.now(UTC)
        for n in pending:
            n.emailed_at = now
    db.commit()
