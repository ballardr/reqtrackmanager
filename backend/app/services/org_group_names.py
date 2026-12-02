"""
Module: services.org_group_names

The rule that an organisation's group names are unique, as a project's group names already are.

Responsibilities:
- `name_taken` / `require_unique_name`: the check every path that creates or renames an organisation group makes
  (the administrator's create, SCIM create, replace and patch, and bundle import).
- `unique_name_for`: a free name for a bundle import, adding a number to a clash.
- `duplicate_names`: groups that already share a name, listed for an administrator (they are never renamed).

Design decisions:
- Names compare without case and without surrounding space.
- The check is application level: groups created before the rule may share a name, so a database constraint cannot be
  added without renaming them. Writes take the organisation's handle lock so two creations cannot both pass.
- Directory sync matches groups by `idp_synced_group_name`, not by name, so it needs no change.
"""

from __future__ import annotations

import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.organization import OrgGroup
from app.services.handles import lock_organization


def name_taken(db: Session, organization_id: uuid.UUID, name: str, *, exclude_id: uuid.UUID | None = None) -> bool:
    """Whether another group of the organisation already has `name`.

    Args:
        db: Active session.
        organization_id: The organisation.
        name: The proposed name.
        exclude_id: A group to ignore (the one being renamed).
    """
    query = select(OrgGroup.id).where(
        OrgGroup.organization_id == organization_id, func.lower(func.trim(OrgGroup.name)) == name.strip().lower()
    )
    if exclude_id is not None:
        query = query.where(OrgGroup.id != exclude_id)
    return db.scalar(query.limit(1)) is not None


def require_unique_name(db: Session, organization_id: uuid.UUID, name: str, *, exclude_id: uuid.UUID | None = None) -> None:
    """Raises 409 when another group of the organisation has `name`.

    Raises:
        HTTPException: 409 with a message naming the clash.
    """
    lock_organization(db, organization_id)
    if name_taken(db, organization_id, name, exclude_id=exclude_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "A group with this name already exists in the organisation.")


def unique_name_for(db: Session, organization_id: uuid.UUID, name: str, taken: set[str]) -> str:
    """`name`, or `name (2)`, `name (3)`... when the organisation or `taken` (names chosen in the same import) has it.

    Args:
        db: Active session.
        organization_id: The organisation.
        name: The wanted name.
        taken: Lower-case names already chosen earlier in this unit of work (updated with the result).

    Returns:
        A name no group has.
    """
    candidate, number = name, 1
    while candidate.strip().lower() in taken or name_taken(db, organization_id, candidate):
        number += 1
        candidate = f"{name} ({number})"
    taken.add(candidate.strip().lower())
    return candidate


def duplicate_names(db: Session, organization_id: uuid.UUID) -> list[tuple[str, list[uuid.UUID]]]:
    """Groups of the organisation that share a name, for an administrator to resolve.

    Returns:
        `(name, group ids)` per shared name, in name order.
    """
    by_name: dict[str, list[OrgGroup]] = {}
    for group in db.scalars(select(OrgGroup).where(OrgGroup.organization_id == organization_id).order_by(OrgGroup.name, OrgGroup.created_at)):
        by_name.setdefault(group.name.strip().lower(), []).append(group)
    return [(groups[0].name, [g.id for g in groups]) for groups in by_name.values() if len(groups) > 1]
