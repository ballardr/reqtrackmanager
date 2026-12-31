"""
Module: services.ended_filter

The query conditions that leave out records that have been dropped (Withdrawn or Abandoned), for every record type with a
lifecycle.

Responsibilities:
- `live_versioned`: the condition over a versioned type, read from its current version's status.
- `live_flat`: the condition over a type whose status is a column of the record itself.

Design decisions:
- The dropped states come from the type's registered lifecycle (`state_kinds`), never a list kept beside the query, so a
  state added to a lifecycle is left out here without an edit.
- A type with no dropped state yields a condition that keeps every row.

Dependencies: `modules.registry`.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import ColumnElement, String, cast, exists, or_, true
from sqlalchemy.orm import aliased

from app.modules.registry import dropped_states


def live_versioned(artefact_type: str, model: Any, version_model: Any, fk: Any) -> ColumnElement[bool]:
    """Keeps a record whose current version is not in a dropped state.

    Args:
        artefact_type: The registered record type.
        model: The record model (`id`).
        version_model: Its version model (`status`, `valid_to`).
        fk: The version model's column naming the record.

    Returns:
        A correlated `EXISTS` clause over `model`, reading its own alias of the version table so a query that already
        joins the version table is not correlated away.
    """
    dropped = dropped_states(artefact_type)
    if not dropped:
        return true()
    current = aliased(version_model)
    return exists().where(
        getattr(current, fk.key) == model.id, current.valid_to.is_(None),
        cast(current.status, String).notin_(sorted(dropped)),
    )


def live_flat(artefact_type: str, status_column: Any) -> ColumnElement[bool]:
    """Keeps a record whose own status column is not in a dropped state.

    Args:
        artefact_type: The registered record type.
        status_column: The record's status column.

    Returns:
        The condition (always true for a type with no dropped state; a row with no status is kept).
    """
    dropped = dropped_states(artefact_type)
    if not dropped:
        return true()
    return or_(status_column.is_(None), cast(status_column, String).notin_(sorted(dropped)))


def shows_ended(artefact_type: str, include_ended: bool, status: str | None) -> bool:
    """Whether a list includes ended records: when asked for, or when its status filter names an ended state.

    Args:
        artefact_type: The registered record type.
        include_ended: The list's own switch for ended records.
        status: The status the list is filtered to, if any.

    Returns:
        True when ended records belong in the list's rows.
    """
    return include_ended or (status is not None and status in dropped_states(artefact_type))
