"""
Module: schemas.group_history

Response models of a group's change history (`services.group_history`): one entry per recorded change to an
organisation group or a project group, and a page of them.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel

from app.schemas.principal import PrincipalOut


class GroupHistoryEntryOut(BaseModel):
    """One recorded change to a group.

    Attributes:
        id: The audit event.
        timestamp: When it happened, a UTC instant.
        group_kind: `org_group` or `project_group`.
        group_id: The group changed.
        group_name: The group's name now, or its last recorded name once deleted; `None` when neither is known.
        group_exists: Whether the group still exists.
        project_id: The project of a project group, or the project a role of an organisation group was given in.
        project_name: Its name.
        change: What changed: `created`, `renamed`, `deleted`, `settings_changed`, `member_added`, `member_removed`,
            `manager_added`, `manager_changed`, `manager_removed`, `role_granted` or `role_revoked`.
        category: The Kind filter's value: `membership`, `managers`, `roles` or `settings`.
        source: How the change came about: `manual`, `sso`, `directory`, `import`, `template`,
            `organisation_membership` or `system`.
        actor: Who made the change; `None` for provisioning or the system.
        member: The person or group a membership or manager change names.
        member_project_name: The name of the project a membership change names, when the member is a source project
            (every member of that project belongs to the group); `member` is then `None`.
        role_kind: `project`, `module` or `custom` for a role change.
        role_key: The role's key (a project role value, `module:role`, a custom role's name).
        role_label: The role as a person reads it.
        before: The values before the change.
        after: The values after it.
    """

    id: UUID
    timestamp: datetime
    group_kind: Literal["org_group", "project_group"]
    group_id: UUID
    group_name: str | None
    group_exists: bool
    project_id: UUID | None = None
    project_name: str | None = None
    change: str
    category: str
    source: str
    actor: PrincipalOut | None = None
    member: PrincipalOut | None = None
    member_project_name: str | None = None
    role_kind: str | None = None
    role_key: str | None = None
    role_label: str | None = None
    before: Any = None
    after: Any = None


class GroupHistoryPageOut(BaseModel):
    """One page of a group's history and how many entries match."""

    entries: list[GroupHistoryEntryOut]
    total: int
