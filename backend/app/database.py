"""
Module: database

Provides the SQLAlchemy engine, session factory, and declarative base used
throughout the application. This module has no knowledge of any specific
domain model; it only wires up connectivity, DB statement metrics and the
request lookup cache (`lookup_cache`).

External dependencies: SQLAlchemy, PostgreSQL (via psycopg2).
"""

from collections.abc import Generator, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy import create_engine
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
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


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
