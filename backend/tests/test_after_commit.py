"""
Module: tests.test_after_commit

Work deferred until a commit (`services.after_commit`) and the notification email that uses it: sent only for a stored
notification, off the request, with `emailed_at` set only once the relay accepts the message.
"""

from __future__ import annotations

import logging
import threading
import uuid

import pytest
from sqlalchemy import select, text

from app.config import get_settings
from app.database import SessionLocal
from app.models.notification import Notification, NotificationType
from app.models.user import User
from app.services import after_commit, notifications


@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def _begin(db) -> None:
    db.execute(text("SELECT 1"))


def test_work_runs_only_after_the_commit(db):
    ran: list[str] = []
    _begin(db)
    after_commit.defer(db, ran.append, "a")
    db.flush()
    assert ran == []
    db.commit()
    assert ran == ["a"]
    _begin(db)
    db.commit()
    assert ran == ["a"]


@pytest.mark.parametrize("end", ["rollback", "close"])
def test_work_is_dropped_when_the_transaction_is_not_committed(db, end):
    ran: list[str] = []
    _begin(db)
    after_commit.defer(db, ran.append, "a")
    getattr(db, end)()
    _begin(db)
    db.commit()
    assert ran == []


def test_a_released_savepoint_does_not_run_the_work(db):
    ran: list[str] = []
    _begin(db)
    savepoint = db.begin_nested()
    after_commit.defer(db, ran.append, "inner")
    savepoint.commit()
    assert ran == []
    db.commit()
    assert ran == ["inner"]


def test_a_savepoint_rollback_keeps_the_outer_work(db):
    ran: list[str] = []
    _begin(db)
    after_commit.defer(db, ran.append, "outer")
    db.begin_nested().rollback()
    db.commit()
    assert ran == ["outer"]


def test_a_failure_is_logged_without_its_message_and_does_not_reach_the_caller(db, caplog):
    def fail() -> None:
        raise ConnectionError("relay refused person@example.com")

    _begin(db)
    after_commit.defer(db, fail)
    with caplog.at_level(logging.WARNING):
        db.commit()
    assert "ConnectionError" in caplog.text
    assert "person@example.com" not in caplog.text


def test_background_work_leaves_the_committing_thread_free(db, monkeypatch):
    monkeypatch.setattr(after_commit, "run_inline", False)
    release = threading.Event()
    done = threading.Event()

    def slow() -> None:
        assert release.wait(30)
        done.set()

    _begin(db)
    after_commit.defer(db, slow)
    db.commit()
    assert not done.is_set()
    release.set()
    assert after_commit.drain(30) == 0
    assert done.is_set()


def test_drain_reports_work_that_did_not_finish(db, monkeypatch):
    monkeypatch.setattr(after_commit, "run_inline", False)
    release = threading.Event()
    _begin(db)
    after_commit.defer(db, release.wait, 30)
    db.commit()
    assert after_commit.drain(0.05) == 1
    release.set()
    assert after_commit.drain(30) == 0


def test_a_requests_work_starts_after_its_response_as_one_batch(monkeypatch):
    from starlette.applications import Starlette
    from starlette.responses import JSONResponse
    from starlette.routing import Route
    from starlette.testclient import TestClient

    monkeypatch.setattr(after_commit, "run_inline", False)
    ran: list[tuple[str, str]] = []
    answered: list[bool] = []

    def work(name: str) -> None:
        ran.append((name, threading.current_thread().name))

    def endpoint(_request):
        with SessionLocal() as db:
            for name in ("first", "second"):
                _begin(db)
                after_commit.defer(db, work, name)
                db.commit()
        threading.Event().wait(0.1)
        answered.append(not ran)
        return JSONResponse(True)

    app = Starlette(routes=[Route("/", endpoint, methods=["POST"])])
    app.add_middleware(after_commit.AfterResponseMiddleware)
    assert TestClient(app).post("/").status_code == 200
    assert after_commit.drain(30) == 0
    assert answered == [True]
    assert [name for name, _thread in ran] == ["first", "second"]
    assert len({thread for _name, thread in ran}) == 1


def _recipient(db) -> User:
    user = User(email=f"{uuid.uuid4().hex}@example.com", display_name="Recipient", password_hash="x")
    db.add(user)
    db.commit()
    return user


def _notify(db, user: User) -> uuid.UUID:
    created = notifications.notify(db, user, notification_type=NotificationType.REQUIREMENTS_UPDATED, title="Changed")
    assert created is not None
    return created.id


def _emailed_at(notification_id: uuid.UUID):
    with SessionLocal() as db:
        return db.scalar(select(Notification.emailed_at).where(Notification.id == notification_id))


@pytest.fixture
def outbox(monkeypatch) -> list[str]:
    sent: list[str] = []
    monkeypatch.setattr(notifications, "send_email", lambda to, *_args, **_kwargs: sent.append(to))
    return sent


def test_a_notification_is_emailed_after_it_is_committed(db, outbox):
    user = _recipient(db)
    notification_id = _notify(db, user)
    db.flush()
    assert outbox == []
    db.commit()
    assert outbox == [user.email]
    assert _emailed_at(notification_id) is not None


def test_a_notification_that_is_not_stored_is_not_emailed(db, outbox):
    user = _recipient(db)
    _notify(db, user)
    db.rollback()
    assert outbox == []


def test_a_notification_rolled_back_in_a_savepoint_is_not_emailed(db, outbox):
    user = _recipient(db)
    savepoint = db.begin_nested()
    _notify(db, user)
    db.flush()
    savepoint.rollback()
    db.commit()
    assert outbox == []


def test_nothing_is_queued_when_delivery_is_disabled(db, outbox, monkeypatch):
    monkeypatch.setattr(get_settings(), "email_delivery", "disabled")
    user = _recipient(db)
    _notify(db, user)
    assert db.info.get("after_commit_work") is None
    db.commit()
    assert outbox == []


def test_a_failed_send_leaves_the_notification_not_emailed(db, monkeypatch):
    def refuse(*_args, **_kwargs):
        raise ConnectionRefusedError("refused")

    monkeypatch.setattr(notifications, "send_email", refuse)
    user = _recipient(db)
    notification_id = _notify(db, user)
    db.commit()
    assert _emailed_at(notification_id) is None


def test_a_notification_is_emailed_once(db, outbox):
    user = _recipient(db)
    notification_id = _notify(db, user)
    db.commit()
    notifications.send_notification_email(notification_id)
    assert outbox == [user.email]
