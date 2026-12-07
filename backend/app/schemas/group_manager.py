"""Pydantic types for group managers and the "Groups I manage" list (`services.group_managers`)."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.schemas.principal import PrincipalOut, PrincipalRef


class GroupManagerCreate(BaseModel):
    """Names a user or group as a manager (`principal`), optionally with the right to appoint managers."""

    principal: PrincipalRef
    may_appoint: bool = False


class GroupManagerUpdate(BaseModel):
    """Sets whether an existing manager may appoint managers."""

    may_appoint: bool


class GroupManagerOut(BaseModel):
    """One manager entry, with the person or group resolved for display (`handle` only for a user, and only while the
    organisation shows handles)."""

    id: UUID
    principal: PrincipalOut
    handle: str | None = None
    may_appoint: bool
    appointed_by: PrincipalOut | None = None
    created_at: datetime


class AccessLineOut(BaseModel):
    """One thing a group grants (a role, where it applies and how it reaches the group)."""

    label: str
    project_id: UUID | None = None
    project_name: str | None = None
    via: str | None = None


class GroupManagersOut(BaseModel):
    """A group's managers and what the caller may do.

    Attributes:
        managers: The entries, oldest first.
        synced: The group's people come from a directory and cannot be changed manually.
        can_change_members: The caller may add and remove members.
        can_appoint: The caller may add, change and remove managers.
        access: What the group grants, for a caller who administers or manages it; null for anyone else.
    """

    managers: list[GroupManagerOut]
    synced: bool
    can_change_members: bool
    can_appoint: bool
    access: list[AccessLineOut] | None = None


class ManagedGroupMemberOut(BaseModel):
    """A member of a group a person manages: a user, a nested organisation group or (read-only) a project roster."""

    type: Literal["user", "org_group", "project"]
    id: UUID
    label: str
    handle: str | None = None


class ManagedGroupOut(BaseModel):
    """A group the caller manages, with its members, for the "Groups I manage" screen."""

    kind: Literal["org_group", "project_group"]
    id: UUID
    name: str
    organization_id: UUID
    project_id: UUID | None = None
    project_name: str | None = None
    synced: bool
    can_appoint: bool
    manager_count: int
    members: list[ManagedGroupMemberOut]
    managers: list[GroupManagerOut]
    access: list[AccessLineOut]
