"""
Module: schemas.member_role_visibility

Request and response models for who may see members' roles (`routers.member_role_visibility`).
"""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel

from app.models.enums import ProjectRole
from app.schemas.org import ModuleRoleGrantOut
from app.services.member_role_visibility import Visibility


class MemberRoleVisibilityOut(BaseModel):
    """A project's effective setting and what it means for the caller.

    Attributes:
        visibility: The effective value: `managers` or `members`.
        source: The tier that set it: `project`, `parent_project` or `organization`.
        enforced: Whether the organisation limits every project to `managers`.
        own_visibility: The project's own value (`None` follows the nearest ancestor project, else the organisation).
        organization_visibility: The organisation's default.
        has_parent: Whether the project has a parent project.
        can_manage: Whether the caller may manage the project's settings.
        can_see_roles: Whether the caller may read the member list with roles.
    """

    visibility: Visibility
    source: str
    enforced: bool = False
    own_visibility: Visibility | None = None
    organization_visibility: Visibility
    has_parent: bool = False
    can_manage: bool
    can_see_roles: bool


class ProjectMemberVisibilitySet(BaseModel):
    """Sets the project's own value; `None` follows the nearest ancestor project, else the organisation."""

    visibility: Visibility | None = None


class OrgMemberRoleVisibilityOut(BaseModel):
    """The organisation's default and whether it is enforced on every project."""

    visibility: Visibility
    enforced: bool = False


class OrgMemberVisibilitySet(BaseModel):
    """Sets the organisation's default; `enforced` (valid only with `managers`) limits every project to it."""

    visibility: Visibility
    enforced: bool = False


class MemberRoleOut(BaseModel):
    """One member in the read-only list: no email address and no source of access.

    Attributes:
        user_id: The member.
        display_name: Their display name.
        handle: Their handle without the `@`; `None` while the organisation hides handles.
        is_service_account: Whether the member is a service user.
        effective_role: The highest project role they hold.
        roles: Every effective project role, highest first.
        module_roles: Their grants of enabled modules' project roles.
    """

    user_id: UUID
    display_name: str
    handle: str | None = None
    is_service_account: bool = False
    effective_role: ProjectRole
    roles: list[ProjectRole]
    module_roles: list[ModuleRoleGrantOut] = []
