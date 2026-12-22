"""
Module: services.requirement_state

The states in which a requirement has ended, and the query condition that leaves them out.

Responsibilities:
- `END_REQUIREMENT_STATUSES`: the statuses of a requirement that is no longer relied on (Withdrawn, Abandoned).
- `live_requirement`: the `EXISTS` clause that keeps a requirement whose current version is not in one of them.

Design decisions:
- A module of its own with only model imports, so a count, a review sweep or a baseline can use it without importing the
  requirement service.

Dependencies: `models.enums`, `models.requirement`.
"""

from __future__ import annotations

from sqlalchemy import ColumnElement, exists
from sqlalchemy.orm import aliased

from app.models.enums import RequirementStatus
from app.models.requirement import Requirement, RequirementVersion

END_REQUIREMENT_STATUSES = (RequirementStatus.WITHDRAWN, RequirementStatus.ABANDONED)


def live_requirement() -> ColumnElement[bool]:
    """The condition "this requirement's current version is not Withdrawn or Abandoned", over `Requirement`.

    Returns:
        A correlated `EXISTS` clause over its own alias of the version table, so it is usable in any `select` that has
        `Requirement` in scope, including one that joins `RequirementVersion` itself.
    """
    current = aliased(RequirementVersion)
    return exists().where(
        current.requirement_id == Requirement.id, current.valid_to.is_(None), current.status.notin_(END_REQUIREMENT_STATUSES),
    )
