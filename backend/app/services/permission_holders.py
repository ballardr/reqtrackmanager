"""
Module: services.permission_holders

Names the people who hold a right, so a screen that says a setting needs it can say who to ask.

Responsibilities:
- `find_holders`: evaluate a right for a bounded set of candidate people and return the first names, how many more hold
  it and whether every candidate was examined.
- `project_candidates` / `organization_candidates`: the people who might hold a right over a project or an organisation.

Design decisions:
- The caller supplies the test (`holds`), so a permission atom, a role check or a project-settings predicate is named
  the same way and the helper learns no right.
- Only active people are named, by display name and never by email address; the first `shown` in name order are
  returned, so the answer is stable between reads.
- Evaluation is bounded (`examined` people, in name order) because a right is resolved per person; an organisation with
  more candidates than that answers `complete=False` and the screen says "at least".
- Reads run inside `memoize_user_lookups`, so the roles and groups shared by many candidates are read once.

Dependencies: `services.rbac`, `services.record_notices` (the project audience and active users).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.organization import UserOrgRole
from app.models.project import Project
from app.models.user import User
from app.services.rbac import memoize_user_lookups
from app.services.record_notices import active_users, project_audience

#: The people named by default.
DEFAULT_SHOWN = 10
#: The most candidates evaluated in one answer.
DEFAULT_EXAMINED = 300


@dataclass(frozen=True)
class Holders:
    """The people who hold a right.

    Attributes:
        names: Display names of the first holders in name order, at most `shown`.
        more: How many further holders were found among the examined candidates.
        complete: Whether every candidate was examined; `False` means more people may hold the right than counted.
    """

    names: tuple[str, ...]
    more: int
    complete: bool


def project_candidates(db: Session, project: Project) -> set[uuid.UUID]:
    """The people who might hold a right over the project: its members and its organisation's administrators."""
    return project_audience(db, project)


def organization_candidates(db: Session, organization_id: uuid.UUID) -> set[uuid.UUID]:
    """The people who might hold a right over the organisation: every member, administrators included."""
    return set(db.scalars(select(UserOrgRole.user_id).where(UserOrgRole.organization_id == organization_id)))


def find_holders(
    db: Session,
    candidates: set[uuid.UUID],
    holds: Callable[[User], bool],
    *,
    shown: int = DEFAULT_SHOWN,
    examined: int = DEFAULT_EXAMINED,
) -> Holders:
    """Finds who among `candidates` holds a right.

    Args:
        db: Active session (read only).
        candidates: The people to test, for example a project's audience.
        holds: `holds(user)` answers whether that person holds the right.
        shown: The most names to return.
        examined: The most candidates to test, in display-name order.

    Returns:
        The holders: the first `shown` names, the count beyond them and whether every candidate was tested.
    """
    people = sorted(active_users(db, candidates), key=lambda u: (u.display_name.casefold(), str(u.id)))
    tested = people[:examined]
    names: list[str] = []
    count = 0
    with memoize_user_lookups():
        for user in tested:
            if holds(user):
                count += 1
                if len(names) < shown:
                    names.append(user.display_name)
    return Holders(names=tuple(names), more=count - len(names), complete=len(people) <= examined)
