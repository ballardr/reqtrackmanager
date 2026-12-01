"""
Module: schemas.audit

Read-only response models over `AuditEvent` (`app.models.audit`): for endpoints that show an entity's own audit
trail (e.g. the Compliance Module's project-compliance-assessment history) and for the organisation audit log. They live
here, not under `app.modules.compliance`, so any core or module feature needing that shape reuses them.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel


class AuditEventOut(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    entity_type: str
    entity_id: str
    action: str
    actor_id: UUID | None
    detail: dict[str, Any] | None
    created_at: datetime


class OrgAuditEntryOut(BaseModel):
    """One event of the organisation audit log."""

    id: UUID
    timestamp: datetime
    entity_type: str
    entity_id: str
    action: str
    actor_id: UUID | None
    actor_display_name: str | None
    project_id: UUID | None
    """The project an organisation control names, else `null`."""
    project_name: str | None
    subject: str | None
    """The name of what changed, where the event records one."""
    detail: dict[str, Any]
    """The event's recorded values; a configuration change holds `before` and `after`."""


class OrgAuditFacetsOut(BaseModel):
    """What the organisation audit log's filters offer."""

    entity_types: list[str]
    actions: list[str]
    total: int
