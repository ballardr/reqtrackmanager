"""
Module: services.acting_user

Remembers on a request's session who is making the request, so code that reacts to a change (the notices of a state
move) can leave the person out and attribute the notice without every caller passing the user down.

Responsibilities: `remember_actor` (set by the credential check of every authenticated request) and `acting_user_id`.

Design decisions: the value lives in `Session.info`, the same place the request's other per-request facts (a token's
scope, a skip request) are kept, so it ends with the session and never leaks across requests.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

ACTOR_KEY = "acting_user_id"


def remember_actor(db: Session, user_id: uuid.UUID) -> None:
    """Records on the session the person whose request it serves.

    Args:
        db: The request's session.
        user_id: The authenticated person.
    """
    db.info[ACTOR_KEY] = user_id


def acting_user_id(db: Session) -> uuid.UUID | None:
    """The person whose request `db` serves, or `None` for work no request started (a scheduled job)."""
    return db.info.get(ACTOR_KEY)
