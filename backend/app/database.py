"""
Module: database

Provides the SQLAlchemy engine, session factory, and declarative base used
throughout the application. This module has no knowledge of any specific
domain model; it only wires up connectivity, DB statement metrics, the
request lookup cache (`lookup_cache`), the session whose commits can be
held while one request does the work of several (`hold_commits`), the steps
that run before each commit (`before_commit`), and the error a null
character in a text value raises (`NullCharacterError`).

External dependencies: SQLAlchemy, PostgreSQL (via psycopg2).
"""

from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy import create_engine, event
from sqlalchemy.engine import ExceptionContext
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app import lookup_cache, profiling
from app.config import get_settings
from app.metrics import instrument_engine

settings = get_settings()

# `connect_timeout` bounds how long an unreachable database can stall a request
# (notably the /health probe) instead of waiting on the OS TCP timeout.
# The pool bounds how many connections one worker holds (`pool_size` kept, `max_overflow` more under load); the
# deployment's total must stay under PostgreSQL's `max_connections` (see `Settings.db_pool_size`).
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    future=True,
    pool_size=settings.db_pool_size,
    max_overflow=settings.db_max_overflow,
    connect_args={"connect_timeout": 5},
)
instrument_engine(engine)
if settings.profile_mode:
    profiling.instrument_engine(engine)

#: PostgreSQL's code for a JSON value holding a character its text type cannot store.
_UNTRANSLATABLE_CHARACTER = "22P05"


class NullCharacterError(ValueError):
    """A text value holds the null character, which PostgreSQL text cannot store."""


@event.listens_for(engine, "handle_error")
def _name_null_character_errors(context: ExceptionContext) -> None:
    """Raises `NullCharacterError` for a statement refused because of a null character: by the driver for a text value, by
    PostgreSQL for one inside JSON. Handled here because any text a caller sends can hold one, whatever the route.

    Args:
        context: The failed statement.

    Raises:
        NullCharacterError: The cause was a null character. The message holds no value.
    """
    error = context.original_exception
    by_driver = isinstance(error, ValueError) and "NUL (0x00)" in str(error)
    if by_driver or getattr(error, "pgcode", None) == _UNTRANSLATABLE_CHARACTER:
        raise NullCharacterError("Text cannot contain a null character.") from None


_HOLD_COMMITS = "hold_commits"

#: Steps that finish a transaction's work, run in order before each real commit and still able to write and to open
#: savepoints, which SQLAlchemy's own commit event refuses. A held commit does not run them; the one that ends it does.
before_commit: list[Callable[[Session], None]] = []


class HoldableSession(Session):
    """The application's session: a `Session` whose commits `hold_commits` can turn into flushes."""

    def commit(self) -> None:
        """Commits, or, inside `hold_commits`, only writes the pending changes to the open transaction. Loaded records are
        expired either way, so what is read next is what the database holds."""
        if self.info.get(_HOLD_COMMITS):
            self.flush()
            self.expire_all()
            return
        for step in before_commit:
            step(self)
        super().commit()


@contextmanager
def hold_commits(db: Session) -> Iterator[None]:
    """Keeps everything committed through `db` inside the block in one open transaction, for a request that runs a route of
    its own and adds to what the route stored (`services.record_create`). The caller commits or rolls back after the block.

    A rollback inside the block discards everything written since the transaction began, held commits included.

    Args:
        db: A session of `SessionLocal`.

    Raises:
        TypeError: The session cannot hold its commits.
    """
    if not isinstance(db, HoldableSession):
        raise TypeError("Only a session of SessionLocal can hold its commits.")
    db.info[_HOLD_COMMITS] = True
    try:
        yield
    finally:
        db.info.pop(_HOLD_COMMITS, None)


SessionLocal = sessionmaker(bind=engine, class_=HoldableSession, autoflush=False, autocommit=False, future=True)


class Base(DeclarativeBase):
    """Declarative base class shared by all ORM models."""


lookup_cache.install(engine, Base)


_shared_session: ContextVar[Session | None] = ContextVar("shared_session", default=None)


@contextmanager
def share_session(db: Session) -> Iterator[None]:
    """Makes `get_db` hand out `db` for the length of the block, for a request that answers several reads one after
    another (`services.combined_reads`): they use one connection and load a record once.

    Args:
        db: The session to share. Its owner closes it.
    """
    token = _shared_session.set(db)
    try:
        yield
    finally:
        _shared_session.reset(token)


def get_db() -> Generator:
    """FastAPI dependency that yields a database session and closes it after use, or the session of the surrounding
    `share_session` block, which its owner closes.

    Yields:
        A SQLAlchemy Session bound to the configured engine.
    """
    shared = _shared_session.get()
    if shared is not None:
        yield shared
        return
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
