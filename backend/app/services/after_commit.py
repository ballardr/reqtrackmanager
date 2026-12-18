"""
Module: services.after_commit

Work a request hands off until its change is stored: outbound delivery (notification email) that must not delay the
response, hold the transaction and its row locks open while a remote server answers, or happen for a change that is
then not stored.

Responsibilities:
- `defer(db, work, *args)` queues work on a session; it is released once the session's outermost transaction commits
  and is dropped if that transaction ends any other way. Released work runs on a small pool of background threads.
- `AfterResponseMiddleware` holds what a request releases until its response has been sent.
- `drain` waits for queued work at shutdown.

Design decisions:
- Work receives identifiers and opens its own session: the caller's objects and connection are gone by then. A savepoint
  rolled back does not remove what was queued inside it, so work reads what it needs and does nothing when it is absent.
- Work released during a request starts after the response, and all of it as one batch on one thread: a Python thread
  composing a message while the request is still building its answer slows that answer down.
- Delivery is at most once. A failure is logged with the exception's type only (a mail server's message can quote an
  address) and nothing is retried; a worker process that stops loses what it had not run.
- `run_inline` runs work on the committing thread, for a test suite that asserts on its effect, with the request's
  lookup reuse off as in a background thread.

Dependencies: SQLAlchemy, Starlette (types).
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor, wait
from contextvars import ContextVar

from sqlalchemy import event
from sqlalchemy.orm import Session, SessionTransaction
from starlette.types import ASGIApp, Receive, Scope, Send

from app import lookup_cache

logger = logging.getLogger(__name__)

#: Background threads one process runs queued work on.
WORKERS = 2

#: Runs queued work on the committing thread instead of the background pool.
run_inline = False

_Work = tuple[Callable[..., None], tuple]

_PENDING = "after_commit_work"
#: The work the current request has released, waiting for its response; `None` outside a request.
_held: ContextVar[list[_Work] | None] = ContextVar("after_commit_held", default=None)
_lock = threading.Lock()
_executor: ThreadPoolExecutor | None = None
_running: set[Future] = set()


def defer(db: Session, work: Callable[..., None], *args: object) -> None:
    """Queues `work(*args)` to run after `db`'s outermost transaction commits.

    Args:
        db: The session whose commit releases the work.
        work: What to run; it must open its own session and tolerate a missing record.
        args: Its arguments: identifiers and other plain values, never objects of `db`.
    """
    db.info.setdefault(_PENDING, []).append((work, args))


def _run(work: Callable[..., None], args: tuple) -> None:
    try:
        work(*args)
    except Exception as exc:  # noqa: BLE001 - a delivery failure never reaches the change that was already stored
        logger.warning("Deferred work %s failed: %s", getattr(work, "__name__", "work"), type(exc).__name__)


def _run_batch(batch: list[_Work]) -> None:
    for work, args in batch:
        _run(work, args)


def _submit(batch: list[_Work]) -> None:
    global _executor
    if not batch:
        return
    with _lock:
        if _executor is None:
            _executor = ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="after-commit")
        future = _executor.submit(_run_batch, batch)
        _running.add(future)
    future.add_done_callback(_finished)


def _finished(future: Future) -> None:
    with _lock:
        _running.discard(future)


def drain(timeout: float) -> int:
    """Waits for the work queued so far.

    Args:
        timeout: Longest to wait, in seconds.

    Returns:
        How many batches had not finished when the wait ended; those not yet started are cancelled.
    """
    with _lock:
        waiting = set(_running)
    unfinished = wait(waiting, timeout=timeout).not_done
    for future in unfinished:
        future.cancel()
    if unfinished:
        logger.warning("%d batches of deferred work had not finished after %.0f s", len(unfinished), timeout)
    return len(unfinished)


class AfterResponseMiddleware:
    """Starts the work a request releases only once its response has been sent. A pure ASGI middleware, so the
    endpoint's thread inherits the request's list."""

    def __init__(self, app: ASGIApp) -> None:
        """Wraps `app`."""
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Runs the request, then submits what it released, also when it failed after a commit."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        held: list[_Work] = []
        token = _held.set(held)
        try:
            await self.app(scope, receive, send)
        finally:
            _held.reset(token)
            _submit(held)


@event.listens_for(Session, "after_commit")
def _release(session: Session) -> None:
    if session.in_nested_transaction():
        return
    released: list[_Work] = session.info.pop(_PENDING, [])
    held = _held.get()
    if run_inline:
        with lookup_cache.suspended():
            _run_batch(released)
    elif held is not None:
        held.extend(released)
    else:
        _submit(released)


@event.listens_for(Session, "after_transaction_end")
def _drop(session: Session, transaction: SessionTransaction) -> None:
    if transaction.parent is None:
        session.info.pop(_PENDING, None)
