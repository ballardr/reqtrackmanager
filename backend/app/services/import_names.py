"""
Module: services.import_names

Makes every name a bundle import stores usable, whichever core section or module writes it.

Responsibilities:
- `fitting_names(warnings)`: while the block runs, a new or changed row whose name is blank is stored as "Untitled", and one
  whose name is longer than its column is shortened. Each change is reported as an import warning.
- `fit_name(raw, column)`: the same rule for a name an importer needs before it writes the row.
- `with_bundle_names(rows, model)`: adds the bundle's own spelling of a changed name to a lookup of stored rows by name, so a
  record that refers to the row by that name still finds it.

Design decisions:
- An import is lenient where a request is strict (`schemas.names`): a restore must not fail for a name an earlier release
  stored, so nothing is refused and nothing is changed silently.
- The rule runs at the flush, on the mapped columns, so no importer has to call it and a module's hook cannot miss it.
- Spaces around a name that is not blank are kept: other records of the bundle refer to the row by that exact name.
- A changed name gets a number ("Untitled (2)") where the table, or the list the row belongs to, allows a name once.
- A column whose name may be empty is marked `info=OPTIONAL_NAME` on its model, by the module that owns it.

Dependencies: SQLAlchemy session events and mapped columns; `services.bundle_common.BundleImportWarnings`.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import Column, String, UniqueConstraint, event, func, inspect, select
from sqlalchemy.orm import Mapper, Session

from app.models.column_info import OPTIONAL_NAME_KEY
from app.services.bundle_common import BundleImportWarnings

#: What a record with no name is called.
PLACEHOLDER = "Untitled"
#: The columns that hold a record's own name.
NAME_COLUMNS = frozenset({
    "name", "title", "label", "forward_name", "reverse_name", "display_name", "name_override", "proposed_name",
    "proposed_action_title",
})
#: The most characters of a name a warning quotes.
_QUOTED = 60


@dataclass
class _Import:
    """The import in progress: where warnings go and each changed name as `{table: {bundle name: stored name}}`."""

    warnings: BundleImportWarnings
    changed: dict[str, dict[str, str]] = field(default_factory=dict)
    said: set[str] = field(default_factory=set)

    def report(self, message: str) -> None:
        """Adds a warning once."""
        if message not in self.said:
            self.said.add(message)
            self.warnings.add(message)


_current: ContextVar[_Import | None] = ContextVar("import_names_current", default=None)


@contextmanager
def fitting_names(warnings: BundleImportWarnings) -> Iterator[None]:
    """Applies the rule to every row flushed inside the block. A block inside another one joins it.

    Args:
        warnings: Collects one message for each changed name.
    """
    if _current.get() is not None:
        yield
        return
    token = _current.set(_Import(warnings))
    try:
        yield
    finally:
        _current.reset(token)


def quoted(name: str) -> str:
    """A name in quotation marks for a warning, cut when it is long."""
    return repr(name if len(name) <= _QUOTED else f"{name[:_QUOTED]}…")


def _fitted(raw: str, limit: int, number: int = 1) -> str:
    """`raw`, or the placeholder when blank, cut to `limit`; from the second attempt on it ends in the number."""
    base = raw if raw.strip() else PLACEHOLDER
    suffix = f" ({number})" if number > 1 else ""
    return base[: limit - len(suffix)].rstrip() + suffix if suffix or len(base) > limit else base


def _message(what: str, raw: str, stored: str, limit: int) -> str:
    if not raw.strip():
        return f"{what}: a blank name was imported as {quoted(stored)}."
    return f"{what}: a name longer than {limit} characters was shortened to {quoted(stored)}."


def _what(mapper: Mapper[Any]) -> str:
    """A mapped class in words: `ProjectStage` is "Project stage"."""
    words = re.sub(r"(Definition|Version)$", "", mapper.class_.__name__)
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", words).capitalize()


def fit_name(raw: Any, column: Any, *, what: str | None = None, placeholder: str = PLACEHOLDER) -> str:
    """A bundle's name as it will be stored in `column`, reported when it differs. Uniqueness is the caller's.

    Args:
        raw: The bundle's value; anything but text counts as blank.
        column: The mapped attribute, such as `OrgGroup.name`.
        what: What the name belongs to, for the warning; the column's class in words by default.
        placeholder: What a blank name becomes.

    Returns:
        A name that is not blank and fits the column.
    """
    text = raw if isinstance(raw, str) else ""
    stored = _fitted(text if text.strip() else placeholder, column.type.length)
    current = _current.get()
    if stored != text and current is not None:
        current.report(_message(what or _what(column.class_.__mapper__), text, stored, column.type.length))
    return stored


def with_bundle_names[T](rows: dict[str, T], model: type[Any], *, key: Callable[[str], str] = str) -> dict[str, T]:
    """Adds each changed name's bundle spelling to a lookup.

    Args:
        rows: Rows by stored name; extended in place.
        model: The class the rows belong to.
        key: How the lookup makes a key of a name (`str.casefold` when it ignores case).

    Returns:
        `rows`.
    """
    current = _current.get()
    for raw, stored in (current.changed.get(model.__tablename__, {}) if current is not None else {}).items():
        if key(stored) in rows:
            rows.setdefault(key(raw), rows[key(stored)])
    return rows


def _name_columns(mapper: Mapper[Any]) -> list[tuple[str, Column[Any], int]]:
    """`(attribute, column, length)` of the class's name columns."""
    return [
        (prop.key, column, column.type.length) for prop in mapper.column_attrs for column in prop.columns[:1]
        if isinstance(column, Column) and column.name in NAME_COLUMNS and isinstance(column.type, String) and column.type.length
    ]


def _scopes(mapper: Mapper[Any], column: Column[Any]) -> list[list[str]]:
    """The other attributes of each rule that allows a name once: the table's unique constraints and indexes, and the
    project for a name in a project's own list."""
    table: Any = mapper.local_table
    groups = [list(c.columns) for c in table.constraints if isinstance(c, UniqueConstraint)]
    groups += [list(i.columns) for i in table.indexes if i.unique]
    scopes = [[mapper.get_property_by_column(c).key for c in group if c is not column] for group in groups if column in group]
    return [*scopes, ["project_id"]] if column.name == "name_override" else scopes


def _taken(session: Session, record: Any, mapper: Mapper[Any], attribute: str, column: Column[Any], name: str) -> bool:
    """Whether another row, stored or about to be, has `name` where only one may."""
    model = mapper.class_
    for scope in _scopes(mapper, column):
        owner = {key: getattr(record, key) for key in scope}
        if any(value is None for value in owner.values()):
            continue
        for other in session.new:
            if other is not record and type(other) is model and all(getattr(other, k) == v for k, v in owner.items()) \
                    and str(getattr(other, attribute) or "").lower() == name.lower():
                return True
        same = [getattr(model, k) == v for k, v in owner.items()]
        if session.scalar(select(func.count()).select_from(model).where(func.lower(getattr(model, attribute)) == name.lower(), *same)):
            return True
    return False


def _record_code(session: Session, record: Any, mapper: Mapper[Any]) -> str:
    """The code a person knows the record by, its own or its parent's when `record` is a version, or an empty string."""
    own = getattr(record, "unique_code", None)
    if isinstance(own, str):
        return own
    if not mapper.class_.__name__.endswith("Version"):
        return ""
    classes = {m.local_table: m.class_ for m in mapper.registry.mappers}
    for column in mapper.columns:
        for key in column.foreign_keys:
            parent = classes.get(key.column.table)
            identity = getattr(record, mapper.get_property_by_column(column).key)
            if parent is not None and hasattr(parent, "unique_code") and identity is not None:
                held = session.get(parent, identity)
                return str(held.unique_code) if held is not None else ""
    return ""


@event.listens_for(Session, "before_flush")
def _fit_flushed_names(session: Session, _context: Any, _instances: Any) -> None:
    """Applies the rule to the rows about to be written, during an import only."""
    current = _current.get()
    if current is None:
        return
    for record in [*session.new, *session.dirty]:
        mapper = inspect(type(record))
        for attribute, column, limit in _name_columns(mapper):
            raw = getattr(record, attribute)
            if not isinstance(raw, str) or not inspect(record).attrs[attribute].history.has_changes():
                continue
            blank = not raw.strip()
            if not blank and len(raw) <= limit:
                continue
            if blank and (column.info.get(OPTIONAL_NAME_KEY) or (raw == "" and column.nullable and attribute != "name_override")):
                continue
            if blank and attribute == "name_override" and record.org_type_id is not None:
                # An override without a name shows the organisation's name.
                setattr(record, attribute, None)
                continue
            number = 1
            while _taken(session, record, mapper, attribute, column, stored := _fitted(raw, limit, number)):
                number += 1
            setattr(record, attribute, stored)
            current.changed.setdefault(mapper.local_table.name, {})[raw] = stored
            code = _record_code(session, record, mapper)
            current.report(_message(f"{_what(mapper)} {code}".strip(), raw, stored, limit))
