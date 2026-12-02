"""
Module: models.audit

Generic audit trail models. `AuditEvent` captures creation/modification of
organisational and project structures (groups, roles, projects, stages,
components/categories) that don't otherwise have their own version history
table (C-A-05). `LoginEvent` captures authentication attempts (C-A-07).

Note on C-A-08 (recording when a notification was read): the notification
feature itself (C-N-01..05) is entirely Pelion (v2) scope, so there is
nothing for a "notification read" event to attach to in Ossa (v1). This is
flagged in docs/decisions.md as a documentation dependency rather than
implemented speculatively ahead of the feature it depends on.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String
from sqlalchemy import text as sa_text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import UUIDPKMixin


class AuditEvent(UUIDPKMixin, Base):
    """A single logged action against an entity.

    Attributes:
        entity_type: Short name of the entity affected, e.g. "project",
            "project_group", "requirement", "change_request".
        entity_id: Primary key of the affected entity.
        action: What happened, e.g. "created", "updated", "archived",
            "approved", "member_added".
        actor_id: The user who performed the action; null for system
            actions.
        detail: Optional structured detail (e.g. changed fields).
        organization_control: Whether an event that names a project is also part of the organisation audit log.

    `organization_id`/`project_id` use `ondelete="SET NULL"`, not CASCADE —
    unlike everything else scoped to an organisation, the audit trail is
    meant to survive its subject being gone entirely (including a genuine
    hard `DELETE /orgs/{id}`): "who did what, when" remains real history
    even after the organisation it happened in no longer exists, which is
    exactly the kind of record a disposal/incident-investigation process
    needs intact. `entity_type`/`entity_id` (and `detail`) already capture
    the substance of the event, so losing just the FK link costs nothing.
    """

    __tablename__ = "audit_events"
    # The table grows with every write and was read by sequential scan: a record's activity timeline filters on
    # (entity_type, entity_id) and on (project_id, entity_type); the project column also makes the `SET NULL` of a
    # project's deletion an index lookup instead of a scan of the whole trail.
    __table_args__ = (
        Index("ix_audit_events_entity", "entity_type", "entity_id"),
        # The organisation audit log reads one organisation's events newest first.
        Index("ix_audit_events_org_time", "organization_id", "created_at"),
        Index("ix_audit_events_project_type", "project_id", "entity_type", "created_at"),
        # A record's change history asks for a project's events about one record by id alone (its events may carry
        # several entity types), which `ix_audit_events_project_type` cannot narrow.
        Index("ix_audit_events_project_entity", "project_id", "entity_id"),
        # A record's activity timeline asks for the generic link events naming it at either end by the id kept in
        # `detail`; these partial expression indexes make that a lookup, not a read of every link event of the project.
        Index("ix_audit_events_link_source", sa_text("(detail ->> 'source_id')"), postgresql_where=sa_text("entity_type = 'artefact_link'")),
        Index("ix_audit_events_link_target", sa_text("(detail ->> 'target_id')"), postgresql_where=sa_text("entity_type = 'artefact_link'")),
    )

    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True
    )
    entity_type: Mapped[str] = mapped_column(String(50))
    entity_id: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(50))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    organization_control: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LoginEvent(UUIDPKMixin, Base):
    """A record of a login attempt, successful or not (C-A-07).

    Attributes:
        ip_address: Client IP address as seen by the backend.
        location: Reserved for future IP geolocation enrichment; left null
            in v1 (see docs/decisions.md).
        kind: Which door the attempt used: `password` (sign-in with a password), `second_factor`, `sso` or
            `throttled` (refused by the progressive delay without checking the password). Only failed `password`
            attempts count towards the delay: the second factor has its own lockout and a refused attempt must
            not extend the wait.
    """

    __tablename__ = "login_events"
    __table_args__ = (
        Index("ix_login_events_email_created", "email_attempted", "created_at"),
        Index("ix_login_events_ip_created", "ip_address", "created_at"),
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    email_attempted: Mapped[str] = mapped_column(String(255))
    ip_address: Mapped[str] = mapped_column(String(64))
    location: Mapped[str | None] = mapped_column(String(255), nullable=True)
    success: Mapped[bool] = mapped_column(Boolean)
    kind: Mapped[str] = mapped_column(String(20), default="password", server_default="password")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
