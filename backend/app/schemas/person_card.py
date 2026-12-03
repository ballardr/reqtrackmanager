"""
Module: schemas.person_card

Response model of the person hover card (`routers.person_card`).
"""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel

from app.models.enums import ProjectRole


class PersonCardOut(BaseModel):
    """What the hover card shows about one person, limited to what the caller may see.

    Attributes:
        user_id: The person.
        display_name: Their display name.
        handle: Their handle without the `@`; `None` while the organisation hides handles or none exists.
        email: Their email address, as the organisation directory shows it; `None` for an archived person and for a
            service user without a deliverable address.
        is_service_account: Whether the person is a service user.
        is_archived: Whether the person has been archived (a past contributor, no longer in the directory).
        roles: Their effective project roles, highest first; `None` when no project was asked about or the caller may
            not read members' roles (the project setting `member_role_visibility`), `[]` when they hold none.
        module_roles: The names of their grants of the project's enabled modules' roles (empty whenever `roles` is `None`).
    """

    user_id: UUID
    display_name: str
    handle: str | None = None
    email: str | None = None
    is_service_account: bool = False
    is_archived: bool = False
    roles: list[ProjectRole] | None = None
    module_roles: list[str] = []
