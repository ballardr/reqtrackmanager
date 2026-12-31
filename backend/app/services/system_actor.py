"""
Module: services.system_actor

The organisation's system user: the actor of a change the product makes by policy, so that the audit trail, a comment and
a record's history name "System" instead of a person.

Responsibilities:
- `system_user`: the system user of an organisation, created on first use.
- `is_system_user_id` / `system_user_ids`: which accounts are system users, so activity and listings can leave them out.

Design decisions:
- It is a service user (`User.is_service_account`) with a `ServiceUserProfile` whose `is_system` flag is set, so notifications,
  comments, audit and every lookup keyed on a user work unchanged. It has no password, no sign-in backend, no token and no
  membership role, so it holds no right anywhere: an automatic change runs the type's own move with the policy as the
  authority and never asks the type's rights guard.
- One per organisation, never shared, so one organisation's audit trail and comments never name another's identity.
- It is left out of the service-user administration list, the people pickers and the membership list (none of them reach it:
  they read membership rows and the service-user list filters on `is_system`), and is never given a token (token issue
  reads the service-user list).
- Its address is a generated one on the reserved `.invalid` domain, so nothing is ever delivered to it.

Dependencies: `models.user`, `models.service_user`, `services.service_users`.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.service_user import ServiceUserProfile
from app.models.user import User
from app.services.service_users import SERVICE_AUTH_BACKEND, generated_address

#: The display name the audit trail and comments show for an automatic change.
SYSTEM_USER_NAME = "System"


def system_user(db: Session, organization_id: uuid.UUID) -> User:
    """The organisation's system user, created (flushed, not committed) when it has none.

    Args:
        db: Active session.
        organization_id: The organisation.

    Returns:
        The account that acts for automatic changes in the organisation.
    """
    row = db.execute(  # query-order-ok: at most one system user per organisation
        select(User).join(ServiceUserProfile, ServiceUserProfile.user_id == User.id).where(
            ServiceUserProfile.organization_id == organization_id, ServiceUserProfile.is_system.is_(True),
        )
    ).scalars().first()
    if row is not None:
        return row
    user_id = uuid.uuid4()
    user = User(
        id=user_id, email=generated_address(user_id), display_name=SYSTEM_USER_NAME, password_hash=None,
        auth_backend=SERVICE_AUTH_BACKEND, is_service_account=True,
    )
    db.add(user)
    db.flush()
    db.add(ServiceUserProfile(
        user_id=user.id, organization_id=organization_id, description="Acts for changes the product makes by policy.",
        is_system=True,
    ))
    db.flush()
    return user


def system_user_ids(db: Session, organization_id: uuid.UUID | None = None) -> set[uuid.UUID]:
    """The ids of the system users, of one organisation or of every organisation.

    Args:
        db: Active session (read only).
        organization_id: Only this organisation's, or `None` for all.
    """
    query = select(ServiceUserProfile.user_id).where(ServiceUserProfile.is_system.is_(True))
    if organization_id is not None:
        query = query.where(ServiceUserProfile.organization_id == organization_id)
    return set(db.scalars(query))  # query-order-ok: collected into a set


def is_system_user_id(db: Session, user_id: uuid.UUID | None, known: Collection[uuid.UUID] | None = None) -> bool:
    """Whether `user_id` is a system user (`False` for no user)."""
    if user_id is None:
        return False
    if known is not None:
        return user_id in known
    return db.scalar(
        select(ServiceUserProfile.id).where(ServiceUserProfile.user_id == user_id, ServiceUserProfile.is_system.is_(True))
    ) is not None
