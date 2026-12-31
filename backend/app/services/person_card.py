"""
Module: services.person_card

What the person hover card shows about one organisation member, resolved for one viewer.

Responsibilities:
- `build`: the card of a person in an organisation, with their effective project roles when a project is in scope and
  the viewer may read members' roles (`services.member_role_visibility.caller_may_see`).

Design decisions:
- One lookup applies every disclosure rule, so the card can never show more than the screens it summarises: the email
  address is the organisation directory's (an organisation member sees it; an archived person is not in the directory, so
  has none; a service user shows none without a deliverable address), the handle follows the organisation's handles
  switch, and roles follow the project's role visibility setting.
- A person who is not a member of the organisation has no card (`None`), so a lookup cannot confirm that an account exists
  in another organisation.
- No grant history, group membership or sign-in data is returned; those stay with the screens that govern them.

Dependencies: `models.organization`, `models.user`, `modules.registry`, `services.handles`, `services.member_role_visibility`,
`services.service_users`.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.organization import UserOrgRole
from app.models.project import Project
from app.models.user import User
from app.modules.registry import list_enabled_module_roles
from app.schemas.person_card import PersonCardOut
from app.services import handles, member_role_visibility, service_users


def build(
    db: Session, organization_id: uuid.UUID, user_id: uuid.UUID, *, viewer: User, project: Project | None = None,
) -> PersonCardOut | None:
    """The card of `user_id` in `organization_id` as `viewer` may see it.

    Args:
        db: The session.
        organization_id: The organisation whose directory the person belongs to.
        user_id: The person.
        viewer: The caller, already checked as a member of the organisation (or a viewer of `project`).
        project: A project of that organisation whose roles the card may show.

    Returns:
        The card, or `None` when the person is not a member of the organisation.
    """
    person = db.get(User, user_id)
    is_member = db.scalar(
        select(UserOrgRole.id).where(UserOrgRole.organization_id == organization_id, UserOrgRole.user_id == user_id).limit(1)
    )
    if person is None or is_member is None:
        return None
    card = PersonCardOut(
        user_id=person.id, display_name=person.display_name, handle=handles.handle_for(db, organization_id, person.id),
        email=person.email if not person.is_archived and service_users.can_receive_email(person) else None,
        is_service_account=person.is_service_account, is_archived=person.is_archived,
    )
    if project is not None and member_role_visibility.caller_may_see(db, viewer, project):
        row = member_role_visibility.member_role(db, project, person.id)
        card.roles = row.roles if row else []
        names = {(key, role.role_key): role.name for key, role in list_enabled_module_roles(db, project.organization_id, "project")}
        card.module_roles = [
            names[(g.module_key, g.role_key)] + (f" (through {g.through})" if g.through else "")
            for g in (row.module_roles if row else []) if (g.module_key, g.role_key) in names
        ]
    return card
