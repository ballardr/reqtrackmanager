"""
Module: schemas.people_lookup

Response models of the people lookups an AI client and the API share (`routers.people_lookup`): the caller's own identity,
the people and groups a record may name, and a project's members with its groups.

No model carries an email address: results go to an AI provider, and a person is told apart by name and handle.
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.models.enums import ProjectRole
from app.schemas.org import ModuleRoleGrantOut


class CurrentPersonOut(BaseModel):
    """The caller as an organisation member.

    Attributes:
        user_id: The caller's identifier, the value a record's owner or assignee field takes for the caller.
        display_name: Their display name.
        handle: Their handle in the organisation without the `@`; `None` while the organisation hides handles.
        organization_id: The organisation the handle belongs to.
    """

    user_id: UUID
    display_name: str
    handle: str | None = None
    organization_id: UUID


class AssigneeOut(BaseModel):
    """One user or group that a record of the project accepts as an owner, assignee or decision maker.

    Attributes:
        type: `user`, `org_group` or `project_group`: the `type` of the principal the record takes.
        id: The principal's identifier: the `id` of the principal the record takes.
        display_name: The person's display name, or the group's name.
        handle: A person's handle without the `@`; `None` for a group or while handles are off.
        is_service_account: Whether the user is a service user.
        has_access: Whether the person holds a role in the project; `None` unless the caller may read members' roles
            (`member_role_visibility`) and for a group.
        project_roles: The person's effective project roles, highest first; `None` under the same conditions.
    """

    type: Literal["user", "org_group", "project_group"]
    id: UUID
    display_name: str
    handle: str | None = None
    is_service_account: bool = False
    has_access: bool | None = None
    project_roles: list[ProjectRole] | None = None


class DirectoryMemberOut(BaseModel):
    """A person named inside a group of the directory."""

    user_id: UUID
    display_name: str
    handle: str | None = None


class DirectoryGroupOut(BaseModel):
    """One project group with its roles and who belongs to it.

    Attributes:
        id: The group's identifier.
        name: The group's name.
        roles: The project roles the group holds.
        members: The people who are members of the group directly.
        organization_groups: Organisation groups nested in the group, as `{id, name}`.
    """

    id: UUID
    name: str
    roles: list[ProjectRole]
    members: list[DirectoryMemberOut]
    organization_groups: list[dict[str, str]]


class DirectoryMemberRoleOut(BaseModel):
    """One member of the project with their effective roles (the same shape as the member list)."""

    user_id: UUID
    display_name: str
    handle: str | None = None
    is_service_account: bool = False
    roles: list[ProjectRole]
    module_roles: list[ModuleRoleGrantOut] = []


class ProjectDirectoryOut(BaseModel):
    """A project's members and groups, as the caller may see them.

    Attributes:
        members: The members with their effective roles; `None` when the project limits that list to project managers and
            the caller is not one (`members_withheld` is then `True`).
        members_withheld: Whether the member list was left out for that reason.
        total_members: The number of members before `limit` and `offset`; `None` while withheld.
        groups: The project's groups with their members: visible to every viewer.
    """

    members: list[DirectoryMemberRoleOut] | None
    members_withheld: bool
    total_members: int | None
    groups: list[DirectoryGroupOut]
