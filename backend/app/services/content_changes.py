"""
Module: services.content_changes

Announces every edit of what a record says: a change to the title or a descriptive text field of any registered artefact
type reaches the `on_artefact_changed` hook of each module that has something resting on the record.

Responsibilities:
- `content_sources`: which columns hold each type's title and text, read from its search provider, so a new type is
  covered by its registration.
- Collecting changes as they are flushed (an edited row, or a new version compared with the version it replaces) and
  dropping those a rollback undoes.
- `announce`: before the transaction commits, asking each module which of the changed records it has something resting on
  (`ModuleDefinition.artefact_dependents`) and handing it an `ArtefactChange` for those only.

Design decisions:
- Read from the session, not called by each edit path: a form, a bulk edit, an import and an MCP tool all announce, and no
  type can be left out.
- Announced in the changing transaction, before the commit, so a change and the marks it causes are stored together. The
  hooks open savepoints, which SQLAlchemy refuses in its own commit event, so `database.before_commit` runs this step.
- One question per module for the whole transaction, so an import of many rows costs what one edit costs.
- A new record, a state move, an owner or a review date is not a change to what a record says. The requirement is left
  out because its own version path announces it (`services.requirements`).

Dependencies: `database`, `modules.registry`, `services.artefact_changes`, `services.link_review`.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from sqlalchemy import Enum as SqlEnum
from sqlalchemy import String, Table, UniqueConstraint, event, inspect, select
from sqlalchemy.orm import Mapper, Session, SessionTransaction
from sqlalchemy.sql import visitors

from app import database
from app.code_rules import split_record_label
from app.modules.registry import ArtefactChange, RecordRef, get_search_providers
from app.services import artefact_changes
from app.services.acting_user import acting_user_id

logger = logging.getLogger(__name__)

_PENDING = "content_changes_pending"
_CLOSED = "content_changes_closed_versions"

#: Types whose own service announces an edit of their content.
_ANNOUNCES_ITSELF = frozenset({"requirement"})


@dataclass(frozen=True)
class ContentSource:
    """Where one model keeps the text of one record type.

    Attributes:
        artefact_type: The registered type.
        fields: `{attribute of the model: the name a person knows it by}`, in the order the type declares them.
        record_key: The attribute holding the record's id: `id` on the record itself, the foreign key on a version.
        versioned: The model is the type's version table, where an edit is a new row.
    """

    artefact_type: str
    fields: dict[str, str]
    record_key: str
    versioned: bool


@dataclass
class _Pending:
    """The changed fields of one record, with the transactions the change belongs to."""

    labels: list[str]
    transactions: tuple[SessionTransaction, ...]


def _text_columns(expression: Any) -> Iterator[tuple[type, str]]:
    """The `(model, attribute)` of each mapped free-text column in a column or expression; an enum's stored value is not text."""
    clause = expression.__clause_element__() if hasattr(expression, "__clause_element__") else expression
    for node in visitors.iterate(clause):
        annotations = getattr(node, "_annotations", {})
        parent, key = annotations.get("parententity"), annotations.get("proxy_key")
        if parent is None or key is None:
            continue
        column_type = getattr(node, "type", None)
        if isinstance(column_type, String) and not isinstance(column_type, SqlEnum):
            yield parent.class_, key


def _record_key(model: type, record_model: type) -> str | None:
    """The attribute of a version model that refers to its record, or `None` when `model` is not a version table of it.

    A version table numbers the versions of its record, so the reference is unique together with the version number. That
    tells it from a version table of another type that also names this record (the change request a requirement version came
    from).
    """
    mapper: Mapper[Any] = inspect(model)
    if "version_number" not in mapper.columns:
        return None
    record_mapper: Mapper[Any] = inspect(record_model)
    record_id = record_mapper.local_table.c.id
    table = mapper.local_table
    if not isinstance(table, Table):
        return None
    numbered = [
        {column.name for column in constraint.columns} for constraint in table.constraints
        if isinstance(constraint, UniqueConstraint)
    ]
    for attribute in mapper.column_attrs:
        column = attribute.columns[0]
        if {column.name, "version_number"} in numbered and any(key.column is record_id for key in column.foreign_keys):
            return attribute.key
    return None


@lru_cache(maxsize=1)
def content_sources() -> dict[type, tuple[ContentSource, ...]]:
    """`{model: the record types whose text it holds}` for every searchable type except those that announce themselves.

    A field held by neither the record nor its version table (text shared from a standard) belongs to another record and is
    left out.
    """
    found: dict[type, list[ContentSource]] = {}
    for artefact_type, provider in get_search_providers().items():
        if artefact_type in _ANNOUNCES_ITSELF:
            continue
        record_model = provider.columns.id.class_
        code = getattr(provider.columns.code, "key", None)
        by_model: dict[type, dict[str, str]] = {}
        for label, expression in [("title", provider.columns.title), *((f.label.lower(), f.column) for f in provider.fields)]:
            for model, key in _text_columns(expression):
                if model is not record_model or key != code:
                    by_model.setdefault(model, {}).setdefault(key, label)
        for model, fields in by_model.items():
            versioned = model is not record_model
            record_key = _record_key(model, record_model) if versioned else "id"
            if record_key is not None:
                found.setdefault(model, []).append(ContentSource(artefact_type, fields, record_key, versioned))
    return {model: tuple(sources) for model, sources in found.items()}


def _edited(db: Session, row: Any, fields: dict[str, str]) -> list[str]:
    """The labels of the `fields` whose value differs from what the database holds. An attribute assigned without having
    been read has no known old value, so that one is looked up."""
    state = inspect(row)
    changed, unread = [], []
    for key, label in fields.items():
        history = state.attrs[key].history
        if not history.added:
            continue
        if history.deleted:
            if history.deleted[0] != history.added[0]:
                changed.append(label)
        else:
            unread.append(key)
    if unread:
        model = type(row)
        stored = db.execute(select(*(getattr(model, key) for key in unread)).where(model.id == row.id)).one_or_none()
        if stored is not None:
            changed += [fields[key] for key, value in zip(unread, stored, strict=True) if value != getattr(row, key)]
    return list(dict.fromkeys(changed))


def _replaced(db: Session, row: Any, source: ContentSource) -> Any | None:
    """The version a new version row replaces: the one this transaction closed, else the latest stored one. `None` for the
    first version of a new record."""
    if row.version_number == 1:
        return None
    model, record_id = type(row), getattr(row, source.record_key)
    closed = db.info.get(_CLOSED, {}).get((model, record_id))
    if closed is not None:
        return closed
    return db.scalars(
        select(model).where(getattr(model, source.record_key) == record_id).order_by(model.version_number.desc()).limit(1)
    ).first()


def _collect(db: Session, _context: Any, _instances: Any) -> None:
    """`before_flush`: notes the records whose text this flush changes."""
    if not db.new and not db.dirty:
        return
    sources = content_sources()
    for row in db.dirty:
        for source in sources.get(type(row), ()):
            if source.versioned:
                closed = db.info.setdefault(_CLOSED, {})
                key = (type(row), getattr(row, source.record_key))
                if key not in closed or closed[key].version_number < row.version_number:
                    closed[key] = row
            _note(db, source, getattr(row, source.record_key), _edited(db, row, source.fields))
    for row in db.new:
        for source in sources.get(type(row), ()):
            if not source.versioned:
                continue
            before = _replaced(db, row, source)
            if before is not None:
                labels = [label for key, label in source.fields.items() if getattr(before, key) != getattr(row, key)]
                _note(db, source, getattr(row, source.record_key), labels)


def _note(db: Session, source: ContentSource, record_id: uuid.UUID, labels: list[str]) -> None:
    """Keeps a change until the commit, with the open transactions whose rollback would undo it."""
    if not labels:
        return
    chain: list[SessionTransaction] = []
    current = db.get_nested_transaction() or db.get_transaction()
    while current is not None:
        chain.append(current)
        current = current.parent
    pending: dict[RecordRef, list[_Pending]] = db.info.setdefault(_PENDING, {})
    pending.setdefault((source.artefact_type, record_id), []).append(_Pending(labels, tuple(chain)))


def _forget_rolled_back(db: Session, transaction: SessionTransaction) -> None:
    """`after_soft_rollback`: drops the changes made inside the transaction or savepoint that was undone."""
    db.info.pop(_CLOSED, None)
    pending: dict[RecordRef, list[_Pending]] = db.info.get(_PENDING, {})
    for ref in list(pending):
        pending[ref] = [change for change in pending[ref] if transaction not in change.transactions]
        if not pending[ref]:
            del pending[ref]


def _forget_all(db: Session, transaction: SessionTransaction) -> None:
    """`after_transaction_end`: nothing noted outlives the outermost transaction."""
    if transaction.parent is None:
        db.info.pop(_PENDING, None)
        db.info.pop(_CLOSED, None)


def announce(db: Session) -> None:
    """Hands the changes noted since the transaction began to the modules that have something resting on them. Runs before
    each commit; does nothing when no text changed.

    Args:
        db: The session about to commit.
    """
    from app.services.link_review import summary_of

    db.flush()
    pending: dict[RecordRef, list[_Pending]] = db.info.pop(_PENDING, {})
    if not pending:
        return
    wanted = artefact_changes.modules_affected(db, set(pending))
    actor_id = acting_user_id(db)
    for ref in sorted({ref for refs in wanted.values() for ref in refs}, key=lambda ref: (ref[0], str(ref[1]))):
        summary = summary_of(db, *ref)
        if summary is None:
            continue
        labels = dict.fromkeys(label for change in pending[ref] for label in change.labels)
        name = split_record_label(summary.label)[0] or summary.label
        artefact_changes.notify_artefact_changed(
            db,
            ArtefactChange(
                artefact_type=ref[0], artefact_id=ref[1], project_id=summary.project_id, kind="content_changed",
                summary=f"{name} changed {', '.join(labels)}", actor_id=actor_id,
            ),
            only={key for key, refs in wanted.items() if ref in refs},
        )
    db.flush()
    db.info.pop(_PENDING, None)


def install() -> None:
    """Starts collecting on every session of the application. Called once when the application is assembled."""
    if announce in database.before_commit:
        return
    database.before_commit.append(announce)
    event.listen(database.HoldableSession, "before_flush", _collect)
    event.listen(database.HoldableSession, "after_soft_rollback", _forget_rolled_back)
    event.listen(database.HoldableSession, "after_transaction_end", _forget_all)
