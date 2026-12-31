"""
Module: lookup_cache

Request-scoped reuse of lookup reads during a request: a write asks the same questions (the project's
organisation, the module switches, the caller's roles, the configuration of the record type) many times, and each answer
is one database round trip plus the cost of building and loading it.

Responsibilities:
- `memoized` keeps the answer of a lookup function the same way, so a repeated permission or module-state question
  costs nothing.
- `RequestCached` marks a model whose rows a request may read once and reuse: configuration, module state, membership and
  role tables. A module marks its own models, so no list of tables lives here.
- `reuse_lookups()` turns reuse on for a block; `LookupReuseMiddleware` opens it around every HTTP request.
- A SELECT through any ORM session in the block is answered from the cache when the same statement with the same values
  has already run and every table it read is marked.

Design decisions:
- The tables of a result are taken from the SQL actually sent (eager loads included), not from the statement object.
- Invalidation follows the cursor, so a write through any session or Core connection counts. An insert or update drops
  the results that read a table it names; a delete drops those that read a table it names or one its foreign keys cascade
  to or clear; a row or advisory lock (taken so that later reads see the latest rows), a savepoint rollback, any other
  statement and the end of a transaction drop everything. `KEEPS_LOOKUPS` exempts a lock that guards no marked table.
- A read's key holds the values of an `IN` list as a set, so the same ids listed in another order (a Python `set` iterates in
  an order that differs between runs) are the same lookup and a request's statement count does not depend on it.
- A function's answer is kept only when everything it read was a marked table, it is dropped by a write to any marked
  table, and it is neither used nor kept while the session holds an unsaved change to a marked object.
- A read that locks, refreshes or populates existing objects, loads a column or a relationship, streams, or returns a
  mutable value (a list or a dictionary) is never kept.
- Off outside a block, so background jobs and scripts are unaffected. Within one request, a change committed by
  another transaction after a result was read is not seen again until a write, a lock or the end of the transaction.
- Memory is bounded per request (`Settings.lookup_cache_max_entries` results and `lookup_cache_max_rows` rows, the least
  recently used dropped first; a result with more than a fifth of the row limit is never kept) and per process (the
  statements known never to be kept are remembered as hashes, and at most `_NEVER_KEPT_LIMIT` of them). Zero entries
  switches reuse off.

Dependencies: SQLAlchemy, `config` (the limits).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.engine.result import FrozenResult, Result
from sqlalchemy.orm import DeclarativeBase, ORMExecuteState, Session
from sqlalchemy.sql.elements import BindParameter
from sqlalchemy.sql.selectable import Select
from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import get_settings

#: Execution options for a lock that guards no marked table (a sequence counter), so taking it keeps the cache.
KEEPS_LOOKUPS: dict[str, Any] = {"keeps_lookups": True}

#: A name that can be a table: one after a dot is a column of the table before it, and a column may share a table's name.
_WORD = re.compile(r"(?<![a-z0-9_.])[a-z_][a-z0-9_]*")
_LOCK = re.compile(r"\bFOR\s+(?:NO\s+KEY\s+UPDATE|UPDATE|KEY\s+SHARE|SHARE)\b|\bpg_(?:try_)?advisory", re.IGNORECASE)
_DML = re.compile(r"\b(?:INSERT|UPDATE|DELETE|MERGE|TRUNCATE)\b", re.IGNORECASE)


class RequestCached:
    """Marks a mapped class whose table a write request may read once and reuse (`lookup_cache`).

    Use it for configuration, module state, membership and role tables. Never use it for a table a request polls to see
    another transaction's progress, or for a counter or claim row read without a lock.
    """


@dataclass(frozen=True)
class _Statement:
    """What one SQL string means to the cache."""

    kind: str  # "read", "write", "delete", "clear" or "ignore"
    tables: frozenset[str]


#: A single result may take at most this fraction of a block's row limit.
_LARGEST_RESULT_SHARE = 5


@dataclass
class _Entry:
    result: FrozenResult
    tables: frozenset[str]
    rows: int


@dataclass
class LookupCache:
    """The results kept for one block, never more than its limits.

    Attributes:
        max_entries: Most results kept; 0 keeps none.
        max_rows: Most rows kept across the results.
        entries: Kept results by statement and values, least recently used first.
        memos: Kept function answers by key, at most `max_entries`.
        captures: One list per cache miss being run, collecting what the database was actually asked.
        rows: Rows held by `entries`.
        hits: Reads answered without the database.
    """

    max_entries: int
    max_rows: int
    entries: dict[tuple, _Entry] = field(default_factory=dict)
    memos: dict[tuple, Any] = field(default_factory=dict)
    captures: list[list[_Statement]] = field(default_factory=list)
    rows: int = 0
    hits: int = 0

    def get(self, key: tuple) -> FrozenResult | None:
        """The kept result for `key`, marked as just used."""
        entry = self.entries.pop(key, None)
        if entry is None:
            return None
        self.entries[key] = entry
        self.hits += 1
        self.record(_Statement("read", entry.tables))
        return entry.result

    def fits(self, rows: int) -> bool:
        """Whether a result of `rows` rows is small enough to keep."""
        return self.max_entries > 0 and rows <= self.max_rows // _LARGEST_RESULT_SHARE

    def keep(self, key: tuple, result: FrozenResult, tables: frozenset[str]) -> None:
        """Keeps a result that `fits`, dropping the least recently used ones to stay within the limits."""
        self.discard(key)
        entry = _Entry(result, tables, len(result.data))
        self.entries[key] = entry
        self.rows += entry.rows
        while len(self.entries) > self.max_entries or self.rows > self.max_rows:
            self.discard(next(iter(self.entries)))

    def discard(self, key: tuple) -> None:
        """Drops one result, if it is kept."""
        entry = self.entries.pop(key, None)
        if entry is not None:
            self.rows -= entry.rows

    def record(self, found: _Statement) -> None:
        """Tells every miss being run what it read or wrote."""
        for capture in self.captures:
            capture.append(found)

    def clear(self) -> None:
        """Drops every result and answer."""
        self.entries.clear()
        self.memos.clear()
        self.rows = 0

    def invalidate(self, tables: frozenset[str]) -> None:
        """Drops every result that read one of `tables`, and every function answer when one of them is marked."""
        if tables & _table_names()[0]:
            self.memos.clear()
        for key in [key for key, entry in self.entries.items() if entry.tables & tables]:
            self.discard(key)


_ACTIVE: ContextVar[LookupCache | None] = ContextVar("lookup_cache", default=None)
#: Hashes of the statement shapes (`CacheKey.key`) found to read an unmarked table or to return a mutable value, so they
#: run directly from then on. A hash collision only means a statement is not kept.
_NEVER_KEPT: set[int] = set()
_NEVER_KEPT_LIMIT = 5000


def active_cache() -> LookupCache | None:
    """The cache of the current block, or `None` outside one."""
    return _ACTIVE.get()


@contextmanager
def reuse_lookups() -> Iterator[LookupCache]:
    """Reuses lookup reads for the length of the block. A block inside another shares the outer cache.

    Yields:
        The cache in use.
    """
    current = _ACTIVE.get()
    if current is not None:
        yield current
        return
    settings = get_settings()
    cache = LookupCache(max_entries=settings.lookup_cache_max_entries, max_rows=settings.lookup_cache_max_rows)
    token = _ACTIVE.set(cache)
    try:
        yield cache
    finally:
        _ACTIVE.reset(token)


@contextmanager
def suspended() -> Iterator[None]:
    """Turns reuse off for the block, as it is in a background thread: work started from a request reads the database
    itself, and its statements are not the request's."""
    token = _ACTIVE.set(None)
    try:
        yield
    finally:
        _ACTIVE.reset(token)


class LookupReuseMiddleware:
    """Opens `reuse_lookups()` around each HTTP request. A pure ASGI middleware, so the endpoint's thread inherits the
    block."""

    def __init__(self, app: ASGIApp) -> None:
        """Wraps `app`."""
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Runs the request inside a block."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        with reuse_lookups():
            await self.app(scope, receive, send)


_marked: tuple[int, frozenset[str], frozenset[str]] = (0, frozenset(), frozenset())
_base: type[DeclarativeBase] | None = None


def _cascades() -> dict[str, frozenset[str]]:
    """For each table, the tables a delete from it can also change through a cascading or clearing foreign key."""
    if _base is None:
        return {}
    direct: dict[str, set[str]] = {}
    for table in _base.metadata.tables.values():
        for key in table.foreign_keys:
            if (key.ondelete or "").upper() in ("CASCADE", "SET NULL", "SET DEFAULT"):
                direct.setdefault(key.column.table.name, set()).add(table.name)
    reached: dict[str, frozenset[str]] = {}
    for name in direct:
        seen: set[str] = set()
        pending = [name]
        while pending:
            for child in direct.get(pending.pop(), ()):
                if child not in seen:
                    seen.add(child)
                    pending.append(child)
        reached[name] = frozenset(seen)
    return reached


_cascading: tuple[int, dict[str, frozenset[str]]] = (0, {})


def reached_by_delete(tables: frozenset[str]) -> frozenset[str]:
    """`tables` with every table a delete from one of them can also change."""
    global _cascading
    count = len(_base.metadata.tables) if _base is not None else 0
    if _cascading[0] != count:
        _cascading = (count, _cascades())
    return tables.union(*(_cascading[1].get(name, frozenset()) for name in tables))


def _table_names() -> tuple[frozenset[str], frozenset[str]]:
    """`(marked table names, every table name)` of the registered models, recomputed when a model has been added."""
    global _marked
    if _base is None:
        return frozenset(), frozenset()
    count = len(_base.metadata.tables)
    if _marked[0] != count:
        marked = frozenset(
            table.name
            for mapper in _base.registry.mappers
            if issubclass(mapper.class_, RequestCached)
            for table in mapper.tables
        )
        _marked = (count, marked, frozenset(table.name for table in _base.metadata.tables.values()))
        _classify.cache_clear()
        _NEVER_KEPT.clear()
    return _marked[1], _marked[2]


@lru_cache(maxsize=1024)
def _classify(sql: str) -> _Statement:
    """Reads the kind and the tables of one parameterised SQL string."""
    head = sql.lstrip().split(None, 1)[0].upper() if sql.strip() else ""
    tables = frozenset(_WORD.findall(sql.lower())) & _table_names()[1]
    if head in ("SAVEPOINT", "RELEASE"):
        return _Statement("ignore", tables)
    if _LOCK.search(sql):
        return _Statement("clear", tables)
    if head == "SELECT" or (head == "WITH" and not _DML.search(sql)):
        return _Statement("read", tables)
    if head in ("INSERT", "UPDATE"):
        return _Statement("write", tables)
    if head == "DELETE":
        return _Statement("delete", tables)
    return _Statement("clear", tables)


def _before_cursor_execute(_conn, _cursor, statement: str, _parameters, context, _executemany) -> None:
    cache = _ACTIVE.get()
    if cache is None:
        return
    _table_names()
    found = _classify(statement)
    cache.record(found)
    if found.kind in ("read", "ignore"):
        return
    if context is not None and context.execution_options.get("keeps_lookups"):
        return
    if found.kind == "write" and found.tables:
        cache.invalidate(found.tables)
    elif found.kind == "delete" and found.tables:
        cache.invalidate(reached_by_delete(found.tables))
    else:
        cache.clear()


def _hashable(value: Any) -> Any:
    """`value` as part of a cache key.

    Raises:
        TypeError: If it cannot be made hashable.
    """
    if isinstance(value, list | tuple):
        return tuple(_hashable(item) for item in value)
    if isinstance(value, set | frozenset):
        return frozenset(_hashable(item) for item in value)
    if isinstance(value, dict):
        return tuple(sorted((key, _hashable(item)) for key, item in value.items()))
    hash(value)
    return (type(value), value)


def _bind_key(bind: BindParameter) -> Any:
    """A bound value as part of a cache key; the values of an `IN` list are a set, because the order they are listed in
    (a Python `set` iterates in an order that differs between runs) does not change the rows returned.

    Raises:
        TypeError: If the value cannot be made hashable.
    """
    value = bind.effective_value
    if bind.expanding and isinstance(value, list | tuple | set | frozenset):
        return frozenset(_hashable(item) for item in value)
    return _hashable(value)


def _keepable(frozen: FrozenResult) -> bool:
    """Whether no row holds a mutable value a caller could change for the next reader."""
    for row in frozen.data:
        values = row if isinstance(row, tuple) else getattr(row, "_data", (row,))
        if any(isinstance(value, list | dict | set | bytearray) for value in values):
            return False
    return True


def _only_lookups(capture: list[_Statement]) -> bool:
    """Whether everything a miss did was to read marked tables."""
    marked = _table_names()[0]
    return all(found.kind in ("read", "ignore") and not found.tables - marked for found in capture)


def _unsaved_lookup_change(db: Session) -> bool:
    """Whether the session holds a change to a marked object that has not been written."""
    if any(isinstance(item, RequestCached) for item in db.new) or any(isinstance(item, RequestCached) for item in db.deleted):
        return True
    return any(isinstance(item, RequestCached) and db.is_modified(item) for item in db.dirty)


def memoized[T](db: Session, key: tuple, compute: Callable[[], T]) -> T:
    """`compute()`, reusing the answer it gave earlier in the current `reuse_lookups()` block.

    Use it for a question answered from marked tables only (and from the arguments in `key`); outside a block, while the
    session holds an unsaved change to a marked object, or when `compute` reads any other table, it just computes.

    Args:
        db: The session `compute` reads through.
        key: What identifies the question, unique across callers.
        compute: Answers it. The answer is shared between callers, so it must not be changed by them.

    Returns:
        The answer.
    """
    cache = _ACTIVE.get()
    if cache is None or not cache.max_entries or _unsaved_lookup_change(db):
        return compute()
    full = (id(db), key)
    if full in cache.memos:
        cache.hits += 1
        return cache.memos[full]
    capture: list[_Statement] = []
    cache.captures.append(capture)
    try:
        value = compute()
    finally:
        cache.captures.pop()
    if len(cache.memos) < cache.max_entries and _only_lookups(capture):
        cache.memos[full] = value
    return value


def _do_orm_execute(state: ORMExecuteState) -> Result | None:
    cache = _ACTIVE.get()
    if cache is None or not state.is_select or state.is_column_load or state.is_relationship_load:
        return None
    statement = state.statement
    if not isinstance(statement, Select) or statement._for_update_arg is not None:
        return None
    options = state.execution_options
    if options.get("populate_existing") or options.get("yield_per") or options.get("stream_results"):
        return None
    if not cache.max_entries:
        return None
    mapper = state.bind_mapper
    if mapper is not None and not issubclass(mapper.class_, RequestCached):
        return None  # a read of a record table: nothing to keep, so no cache key is built for it
    shape = statement._generate_cache_key()
    if shape is None or hash(shape.key) in _NEVER_KEPT:
        return None
    try:
        key = (
            id(state.session), shape.key,
            tuple(_bind_key(bind) for bind in shape.bindparams),
            _hashable(state.parameters or {}),
        )
    except TypeError:
        return None
    kept = cache.get(key)
    if kept is not None:
        return kept()
    capture: list[_Statement] = []
    cache.captures.append(capture)
    try:
        frozen = state.invoke_statement().freeze()
    finally:
        cache.captures.pop()
    tables = frozenset().union(*(found.tables for found in capture))
    if not capture:
        return frozen()
    if not tables or not _only_lookups(capture) or not _keepable(frozen):
        if len(_NEVER_KEPT) < _NEVER_KEPT_LIMIT:
            _NEVER_KEPT.add(hash(shape.key))
    elif cache.fits(len(frozen.data)):
        cache.keep(key, frozen, tables)
    return frozen()


def _after_transaction_end(_session: Session, transaction) -> None:
    cache = _ACTIVE.get()
    if cache is not None and transaction.parent is None:
        cache.clear()


def _after_soft_rollback(_session: Session, _previous) -> None:
    cache = _ACTIVE.get()
    if cache is not None:
        cache.clear()


def install(engine: Engine, base: type[DeclarativeBase]) -> None:
    """Connects the cache to the application's engine, sessions and models. Called once, by `app.database`.

    Args:
        engine: The engine whose statements invalidate and fill the cache.
        base: The declarative base whose mapped classes may be marked `RequestCached`.
    """
    global _base
    _base = base
    event.listen(engine, "before_cursor_execute", _before_cursor_execute)
    event.listen(Session, "do_orm_execute", _do_orm_execute)
    event.listen(Session, "after_transaction_end", _after_transaction_end)
    event.listen(Session, "after_soft_rollback", _after_soft_rollback)
