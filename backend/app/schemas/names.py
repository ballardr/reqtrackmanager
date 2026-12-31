"""
Module: schemas.names

The one rule for a name (or title) a request stores: trimmed, not blank, and no longer than its database column.

Responsibilities:
- `name_of(column)`: the constraint a request schema puts on a name field, as
  `name: Annotated[str, name_of(Decision.title)]`, or `Annotated[str, name_of(Decision.title)] | None = None` in an update
  that may leave the name out.

Design decisions:
- The maximum is read from the mapped column, so a schema cannot accept a value its table refuses.
- A minimum length alone accepts a value of spaces, so the value is trimmed before it is measured. The trimmed value is what
  a route sees, so a uniqueness check compares what is stored.
- `backend/tests/test_name_fields.py` fails for a request field that holds a name and has no such rule.

Dependencies: pydantic, SQLAlchemy column metadata.
"""

from __future__ import annotations

from typing import Any

from pydantic import StringConstraints


def name_of(column: Any) -> StringConstraints:
    """The constraint for a request field stored in `column`.

    Args:
        column: The mapped string attribute the name is stored in, such as `Decision.title`.

    Returns:
        Constraints that trim the value and refuse a blank one or one longer than the column.

    Raises:
        ValueError: If the column has no length, so it cannot bound a name.
    """
    length = getattr(column.type, "length", None)
    if not isinstance(length, int):
        raise ValueError(f"{column} has no length to limit a name by.")
    return StringConstraints(strip_whitespace=True, min_length=1, max_length=length)
