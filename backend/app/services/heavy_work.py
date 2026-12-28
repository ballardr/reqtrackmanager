"""
Module: services.heavy_work

Limits how many heavy operations (exports, imports, reports, governance checks, matrix and coverage reads) one organisation
runs at once, so its work cannot take the server's processors from the other organisations.

Responsibilities:
- `effective_limit`: the organisation's own limit, "no limit", or the server default.
- `begin`: a heavy route calls it once the caller is authorised. It takes a place, waits briefly for one, or answers 429; the
  place is given back when the response starts (`HeavyWorkMiddleware`). A second call in a request takes no second place.
- `has_room` / `usage`: the same count for the background queue, whose jobs wait and are never refused, and for the screens.

Design decisions:
- The unit is one operation at work: Python runs one on at most one processor core at a time, so a limit of N is about N cores
  of the web and job processes, plus the statements it runs. A share of processor time or memory per organisation cannot be
  enforced inside processes and a database that organisations share.
- Places are rows, counted under a lock per organisation, so every process and server sees the same count. One thread per
  process renews them; a place whose process died lapses after `LAPSE`.
- Rows are written over a small pool of their own: the request already holds one connection of the main pool, and waiting for a
  second one there could block every request on each other.
- Limits are read when work starts, so a change needs no restart and never stops work in progress.
- Few requests per process may wait (`MAX_WAITING`): each holds a thread and a connection that other organisations need.
- When places cannot be counted the work goes ahead: the limit is for fairness, not access.

Dependencies: `models.heavy_work`, `GeneratedReport` (running background jobs count), `Organization`, `ServerSettings`.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import timedelta
from functools import lru_cache

from fastapi import HTTPException, status
from sqlalchemy import Connection, Engine, create_engine, delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import get_settings
from app.metrics import heavy_work_refused_total, heavy_work_waited_total
from app.models.generated_report import GeneratedReport
from app.models.heavy_work import HeavyOperation, HeavyWorkRefusal
from app.models.organization import Organization, ServerSettings

logger = logging.getLogger(__name__)

#: Where an effective limit comes from.
SOURCE_ORGANIZATION = "organization"
SOURCE_SERVER = "server"

#: How often places are renewed, and how long one lasts without renewal.
RENEW_SECONDS = 15.0
LAPSE = timedelta(seconds=60)
#: How often a waiting request looks for a place.
RETRY_SECONDS = 0.25
#: Requests of one process that may wait at the same time; a further one is answered at once.
MAX_WAITING = 6
#: First key of the lock taken while an organisation's places are counted.
_LOCK_SPACE = 0x52657157

_held: ContextVar[list[uuid.UUID] | None] = ContextVar("heavy_work_places", default=None)
_places: set[uuid.UUID] = set()
_ended: set[uuid.UUID] = set()
_guard = threading.Lock()
_wake = threading.Event()
_keeper: threading.Thread | None = None
_waiting = threading.BoundedSemaphore(MAX_WAITING)


@dataclass(frozen=True)
class Limit:
    """An organisation's effective limit.

    Attributes:
        value: Operations it may run at once, or None when there is no limit.
        source: `SOURCE_ORGANIZATION`, `SOURCE_SERVER`, or None when neither sets one.
    """

    value: int | None
    source: str | None


@dataclass(frozen=True)
class Usage:
    """An organisation's heavy work now: at work, waiting in the background queue, and refused in the last 24 hours."""

    running: int
    waiting: int
    refused: int


@lru_cache(maxsize=1)
def _engine() -> Engine:
    return create_engine(
        get_settings().database_url, pool_pre_ping=True, pool_size=1, max_overflow=1, pool_timeout=2,
        connect_args={"connect_timeout": 5},
    )


def resolve_limit(own: int | None, unlimited: bool, default: int | None) -> Limit:
    """The limit that applies given the organisation's own setting and the server default."""
    if unlimited:
        return Limit(None, SOURCE_ORGANIZATION)
    if own is not None:
        return Limit(own, SOURCE_ORGANIZATION)
    return Limit(default, SOURCE_SERVER if default is not None else None)


def effective_limit(db: Session | Connection, organization_id: uuid.UUID) -> Limit:
    """The limit an organisation has now: its own, else the server default, else none.

    Args:
        db: A session or connection.
        organization_id: The organisation; one that does not exist has the default.

    Returns:
        The limit and where it came from.
    """
    own = db.execute(
        select(Organization.work_limit, Organization.work_limit_unlimited).where(Organization.id == organization_id)
    ).one_or_none()
    default = db.scalar(select(ServerSettings.default_work_limit))
    return resolve_limit(own.work_limit if own else None, bool(own and own.work_limit_unlimited), default)


def _running(db: Session | Connection, organization_id: uuid.UUID) -> int:
    requests = select(func.count()).select_from(HeavyOperation).where(
        HeavyOperation.organization_id == organization_id, HeavyOperation.heartbeat_at > func.now() - LAPSE,
    )
    jobs = select(func.count()).select_from(GeneratedReport).where(
        GeneratedReport.organization_id == organization_id, GeneratedReport.status == "running",
    )
    return db.scalar(select(requests.scalar_subquery() + jobs.scalar_subquery())) or 0


def has_room(db: Session | Connection, organization_id: uuid.UUID, *, lock: bool = True) -> bool:
    """Whether the organisation may start one more operation.

    Args:
        db: A session or connection.
        organization_id: The organisation.
        lock: Hold the organisation's count until the transaction ends, so the caller can take the place it found.
    """
    if lock:
        db.execute(select(func.pg_advisory_xact_lock(_LOCK_SPACE, func.hashtext(str(organization_id)))))
    limit = effective_limit(db, organization_id).value
    return limit is None or _running(db, organization_id) < limit


def usage(db: Session, organization_id: uuid.UUID) -> Usage:
    """The organisation's heavy work now, for the screens that show its limit."""
    waiting = db.scalar(select(func.count()).select_from(GeneratedReport).where(
        GeneratedReport.organization_id == organization_id, GeneratedReport.status == "queued",
    )) or 0
    refused = db.scalar(select(func.coalesce(func.sum(HeavyWorkRefusal.refused), 0)).where(
        HeavyWorkRefusal.organization_id == organization_id, HeavyWorkRefusal.hour > func.now() - timedelta(hours=24),
    )) or 0
    return Usage(_running(db, organization_id), waiting, int(refused))


def _take(organization_id: uuid.UUID, kind: str) -> uuid.UUID | None:
    """Takes a place, or returns None when the organisation is at its limit."""
    place = uuid.uuid4()
    with _engine().begin() as connection:
        if not has_room(connection, organization_id):
            return None
        connection.execute(delete(HeavyOperation).where(
            HeavyOperation.organization_id == organization_id, HeavyOperation.heartbeat_at <= func.now() - LAPSE,
        ))
        connection.execute(insert(HeavyOperation).values(id=place, organization_id=organization_id, kind=kind))
    with _guard:
        _places.add(place)
    _keep()
    return place


def _keep() -> None:
    """Makes sure the thread that renews this process's places is running."""
    global _keeper
    with _guard:
        if _keeper is None or not _keeper.is_alive():
            _keeper = threading.Thread(target=_renew, name="heavy-work-places", daemon=True)
            _keeper.start()


def _renew() -> None:
    while True:
        _wake.wait(RENEW_SECONDS)
        _wake.clear()
        with _guard:
            held, ended = set(_places), set(_ended)
        if not held and not ended:
            continue
        try:
            with _engine().begin() as connection:
                if ended:
                    connection.execute(delete(HeavyOperation).where(HeavyOperation.id.in_(ended)))
                if held:
                    connection.execute(update(HeavyOperation).where(HeavyOperation.id.in_(held)).values(heartbeat_at=func.now()))
        except SQLAlchemyError as exc:
            logger.warning("Heavy work places could not be renewed (%s)", type(exc).__name__)
            continue
        with _guard:
            _ended.difference_update(ended)


def _give_back(places: list[uuid.UUID], *, now: bool) -> None:
    """Gives places back: at once, or by the renewing thread when `now` is off or the database does not answer."""
    if not places:
        return
    given = list(places)
    places.clear()
    with _guard:
        _places.difference_update(given)
    if now:
        try:
            with _engine().begin() as connection:
                connection.execute(delete(HeavyOperation).where(HeavyOperation.id.in_(given)))
            return
        except SQLAlchemyError as exc:
            logger.warning("Heavy work places could not be given back (%s)", type(exc).__name__)
    with _guard:
        _ended.update(given)
    _wake.set()


def _wait_for(organization_id: uuid.UUID, kind: str, seconds: float) -> uuid.UUID | None:
    if seconds <= 0 or not _waiting.acquire(blocking=False):
        return None
    heavy_work_waited_total.inc()
    try:
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            time.sleep(RETRY_SECONDS)
            place = _take(organization_id, kind)
            if place is not None:
                return place
        return None
    finally:
        _waiting.release()


def _note_refusal(organization_id: uuid.UUID) -> int | None:
    """Counts a refusal and returns the limit that caused it."""
    heavy_work_refused_total.inc()
    with _engine().begin() as connection:
        row = upsert(HeavyWorkRefusal).values(organization_id=organization_id, hour=func.date_trunc("hour", func.now()), refused=1)
        connection.execute(row.on_conflict_do_update(
            index_elements=["organization_id", "hour"], set_={"refused": HeavyWorkRefusal.refused + 1},
        ))
        connection.execute(delete(HeavyWorkRefusal).where(HeavyWorkRefusal.hour < func.now() - timedelta(days=2)))
        return effective_limit(connection, organization_id).value


def begin(organization_id: uuid.UUID, kind: str) -> None:
    """Declares that this request does heavy work for an organisation, and takes one of its places.

    Called by the route after the caller is authorised, so a stranger can neither take a place nor learn of the limit. It may
    wait, so an `async` route calls it through `run_in_threadpool`. Outside a request it does nothing.

    Args:
        organization_id: The organisation the work is for.
        kind: export, import, report, check or matrix.

    Raises:
        HTTPException: 429 with `Retry-After` when the organisation stays at its limit.
    """
    places = _held.get()
    if places is None or places:
        return
    try:
        place = _take(organization_id, kind) or _wait_for(organization_id, kind, get_settings().heavy_work_wait_seconds)
        limit = None if place is not None else _note_refusal(organization_id)
    except SQLAlchemyError as exc:
        logger.warning("Heavy work could not be counted; it goes ahead (%s)", type(exc).__name__)
        return
    if place is not None:
        places.append(place)
        return
    allowed = "the most large operations it may run" if limit is None else (
        "1 large operation, the most it may run" if limit == 1 else f"{limit} large operations, the most it may run"
    )
    raise HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        f"Your organisation is already running {allowed} at once (exports, imports, reports and traceability checks). "
        "Try again when one has finished.",
        headers={"Retry-After": "10"},
    )


class HeavyWorkMiddleware:
    """Gives back the place a request took when its response starts, or when the request ends without one. A pure ASGI
    middleware, so the endpoint's thread sees the request's list."""

    def __init__(self, app: ASGIApp) -> None:
        """Wraps `app`."""
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Runs the request."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        places: list[uuid.UUID] = []
        token = _held.set(places)

        async def send_and_release(message: Message) -> None:
            # The file is complete by now: a slow download must not keep the place.
            if places and message["type"] == "http.response.start":
                await run_in_threadpool(_give_back, places, now=True)
            await send(message)

        try:
            await self.app(scope, receive, send_and_release)
        finally:
            _held.reset(token)
            _give_back(places, now=False)
