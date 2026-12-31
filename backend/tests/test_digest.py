"""Tests for the daily email digest batching (C-N-05). Email delivery
itself is mocked here (verified for real against MailHog in
docs/decisions.md's manual verification) so this only exercises the
batching/bookkeeping logic in isolation from network/SMTP availability."""

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.database import SessionLocal
from app.models.notification import DigestMode, Notification
from app.models.scheduled_run import ScheduledRun
from app.models.user import User
from app.services import notifications, scheduled_runs
from tests.conftest import auth_headers


@pytest.mark.asyncio
async def test_daily_digest_batches_notifications_and_marks_emailed(client, admin_token):
    client.patch("/api/v1/auth/me/preferences", json={"email_digest_mode": "daily"}, headers=auth_headers(admin_token))

    # Two password changes -> two notifications, both should be un-emailed
    # (instant delivery only applies to "instant" mode).
    client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "ChangeMe123!", "new_password": "Second123!"},
        headers=auth_headers(admin_token),
    )
    from tests.conftest import login

    token2 = login(client, "admin@example.com", "Second123!")
    client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "Second123!", "new_password": "Third123!"},
        headers=auth_headers(token2),
    )

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == "admin@example.com").one()
        assert user.email_digest_mode == DigestMode.DAILY

        with patch.object(notifications, "send_email_async", new=AsyncMock()) as mock_send:
            await notifications.send_daily_digests(db)
            assert mock_send.await_count == 1
            call_args = mock_send.await_args
            assert call_args.args[0] == "admin@example.com"
            # The digest is a real rendered HTML email (services/email_templates.py),
            # not the old plain-text-only body, and lists both batched notifications.
            html_body = call_args.kwargs["html_body"]
            assert "<html" in html_body.lower()
            assert html_body.count("Your password was changed") == 2

        db.refresh(user)
        from sqlalchemy import select

        pending = db.scalars(
            select(Notification).where(Notification.user_id == user.id, Notification.emailed_at.is_(None))
        ).all()
        assert pending == []

        # Running again with nothing new pending should not send another email.
        with patch.object(notifications, "send_email_async", new=AsyncMock()) as mock_send_again:
            await notifications.send_daily_digests(db)
            assert mock_send_again.await_count == 0
    finally:
        db.close()


@pytest.mark.asyncio
async def test_daily_digest_skips_types_the_user_opted_out_of_by_email(client, admin_token):
    """Regression: `email_enabled=False` suppressed the instant email but the
    row (never emailed) was still swept into the daily digest."""
    client.patch("/api/v1/auth/me/preferences", json={"email_digest_mode": "daily"}, headers=auth_headers(admin_token))
    client.put(
        "/api/v1/notifications/preferences/password_changed", json={"ui_enabled": True, "email_enabled": False},
        headers=auth_headers(admin_token),
    )
    client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "ChangeMe123!", "new_password": "Second123!"},
        headers=auth_headers(admin_token),
    )

    db = SessionLocal()
    try:
        with patch.object(notifications, "send_email_async", new=AsyncMock()) as mock_send:
            await notifications.send_daily_digests(db)
            assert mock_send.await_count == 0
    finally:
        db.close()


def _people(db, count: int) -> list[User]:
    """Daily-digest people, each with one unread notification."""
    people = []
    for n in range(count):
        user = User(
            id=uuid4(), email=f"digest-{n}@example.com", display_name=f"Digest {n}", password_hash="x",
            email_digest_mode=DigestMode.DAILY,
        )
        db.add(user)
        db.flush()
        _notification(db, user, f"Notice {n}")
        people.append(user)
    db.commit()
    return people


def _notification(db, user: User, title: str, *, age: timedelta = timedelta(0), read: bool = False) -> Notification:
    """One stored, un-emailed notification of `user`."""
    now = datetime.now(UTC)
    row = Notification(
        id=uuid4(), user_id=user.id, type="password_changed", title=title, body="", created_at=now - age,
        read_at=now if read else None,
    )
    db.add(row)
    return row


@pytest.fixture
def sent(monkeypatch):
    """Replaces the mail relay with a list of `(address, html)`; an address in `sent.refused` raises."""

    class Sent(list):
        refused: set[str] = set()

    box = Sent()
    box.refused = set()

    async def send(address, subject, text, *, html_body=None, inline_images=None):
        if address in box.refused:
            raise ConnectionError(address)
        box.append((address, html_body))

    monkeypatch.setattr(notifications, "send_email_async", send)
    monkeypatch.setattr(notifications.get_settings(), "email_delivery", "smtp")
    return box


@pytest.mark.asyncio
async def test_restarts_within_a_day_send_one_digest(client, sent):
    """Every restart looks at the stored schedule at once: the first sends, the rest find nothing due."""
    with SessionLocal() as db:
        person = _people(db, 1)[0]
        assert await notifications.run_due_digest() is True
        assert [address for address, _ in sent] == [person.email]
        for _ in range(3):
            _notification(db, person, "Later the same day")
            db.commit()
            assert await notifications.run_due_digest() is False
        assert len(sent) == 1

        row = db.get(ScheduledRun, notifications.DIGEST_RUN_KEY)
        db.refresh(row)
        row.last_run_at -= notifications.DIGEST_INTERVAL
        db.commit()
        assert await notifications.run_due_digest() is True
        assert len(sent) == 2 and sent[1][1].count("Later the same day") == 3


@pytest.mark.asyncio
async def test_the_loop_checks_at_start_and_not_after_a_day(monkeypatch):
    """A process that lives for less than a day still sends the digest that is due."""
    ran = asyncio.Event()

    async def run() -> bool:
        ran.set()
        return True

    monkeypatch.setattr(notifications, "run_due_digest", run)
    task = asyncio.create_task(notifications.run_digest_loop())
    try:
        await asyncio.wait_for(ran.wait(), timeout=5)
    finally:
        task.cancel()


@pytest.mark.asyncio
async def test_one_failure_leaves_the_others_sent_once_and_is_tried_again(client, sent):
    with SessionLocal() as db:
        people = _people(db, 3)
        # The run takes people in id order, so the refused one has people before and after it.
        ordered = [person.email for person in sorted(people, key=lambda person: person.id)]
        sent.refused = {ordered[1]}
        await notifications.send_daily_digests(db)
        assert [address for address, _ in sent] == [ordered[0], ordered[2]]

        sent.refused = set()
        await notifications.send_daily_digests(db)
        assert [address for address, _ in sent] == [ordered[0], ordered[2], ordered[1]]


@pytest.mark.asyncio
async def test_a_digest_holds_unread_notifications_of_the_last_seven_days(client, sent):
    with SessionLocal() as db:
        person = _people(db, 1)[0]
        _notification(db, person, "Six days old", age=timedelta(days=6, hours=23))
        _notification(db, person, "Eight days old", age=timedelta(days=8))
        _notification(db, person, "Already read", read=True)
        db.commit()
        await notifications.send_daily_digests(db)
        assert len(sent) == 1
        html = sent[0][1]
        assert "Notice 0" in html and "Six days old" in html
        assert "Eight days old" not in html and "Already read" not in html


@pytest.mark.asyncio
async def test_nothing_is_claimed_while_email_is_disabled(client, sent, monkeypatch):
    monkeypatch.setattr(notifications.get_settings(), "email_delivery", "disabled")
    with SessionLocal() as db:
        _people(db, 1)
        assert await notifications.run_due_digest() is False
        assert db.get(ScheduledRun, notifications.DIGEST_RUN_KEY) is None
    monkeypatch.setattr(notifications.get_settings(), "email_delivery", "smtp")
    assert await notifications.run_due_digest() is True
    assert len(sent) == 1


def test_two_processes_cannot_hold_one_run(client):
    """The second claim fails while the first is held, a silent claim lapses, and the loser learns it lost."""
    day, start = timedelta(days=1), datetime(2026, 1, 5, 9, 0, tzinfo=UTC)
    with SessionLocal() as one, SessionLocal() as two:
        first = scheduled_runs.claim(one, "work", day, now=start)
        assert first is not None
        assert scheduled_runs.claim(two, "work", day, now=start) is None
        assert scheduled_runs.renew(one, first, now=start + timedelta(minutes=14))
        assert scheduled_runs.claim(two, "work", day, now=start + timedelta(minutes=20)) is None

        second = scheduled_runs.claim(two, "work", day, now=start + timedelta(minutes=30))
        assert second is not None
        assert scheduled_runs.renew(one, first, now=start + timedelta(minutes=31)) is False
        scheduled_runs.complete(one, first)  # the loser's completion changes nothing
        scheduled_runs.complete(two, second)
        assert scheduled_runs.claim(one, "work", day, now=start + timedelta(hours=2)) is None

        # A check a few minutes late does not move the time of day; a long outage starts a new one.
        due = second.counts_from + day
        late = scheduled_runs.claim(one, "work", day, now=due + timedelta(minutes=4))
        assert late is not None and late.counts_from == due
        scheduled_runs.complete(one, late)
        resumed = scheduled_runs.claim(one, "work", day, now=due + timedelta(days=3))
        assert resumed is not None and resumed.counts_from == due + timedelta(days=3)
