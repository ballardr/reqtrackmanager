"""
Module: models.stale_policy

The stored side of stale record handling: the thresholds an organisation or a project sets, and the record of each
reminder the sweep has sent.

Responsibilities:
- `OrganizationStalePolicy` and `ProjectStalePolicy`: days without activity before a record in a working state is
  reminded about and before it is abandoned automatically, for one record type or for every type.
- `RecordStaleReminder`: the reminder sent for a record, so it is sent once per period of inactivity and an automatic
  abandon always follows one.

Design decisions:
- A threshold row names one registered record type, or `ALL_TYPES` for every type; the type is validated against the
  registry when a row is written, never by a database enumeration, so a module's types need no core edit.
- A policy is off by default: no row means no reminder and no automatic abandon.
- A reminder row holds the instant of the last activity it answered. A later activity differs from it, which re-arms the
  reminder; the same value means it was already sent.
- `RecordStaleReminder.artefact_id` has no foreign key (it points into a different table per type), as the other shared
  per-record tables (tags, placements, reviews).
- Not Restricted-classified data.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin, UUIDPKMixin

#: The `artefact_type` of a row that applies to every record type that has no row of its own.
ALL_TYPES = "*"

#: The most days a threshold may be (ten years): a larger value is a mistake, not a policy.
MAX_STALE_DAYS = 3650


class OrganizationStalePolicy(UUIDPKMixin, TimestampMixin, Base):
    """The stale thresholds an organisation sets for the records of its projects and its own records.

    Attributes:
        organization_id: The owning organisation.
        artefact_type: A registered record type, or `ALL_TYPES`.
        remind_after_days: Whole days without activity before the reminder, or `None` for no reminder from this row.
        abandon_after_days: Whole days without activity before the automatic abandon (greater than the reminder days), or
            `None` for none; an abandon always follows a reminder.
        post_comment: Whether the reminder is also posted as a comment on the record by the organisation's system user.
        abandon_reason_id: The organisation end reason (of kind Inactive or Other) the automatic abandon names, or `None`
            for the organisation's Inactive reason.
    """

    __tablename__ = "organization_stale_policies"
    __table_args__ = (
        UniqueConstraint("organization_id", "artefact_type", name="uq_organization_stale_policies_org_type"),
        CheckConstraint(
            "remind_after_days IS NULL OR remind_after_days >= 1", name="ck_organization_stale_policies_remind"
        ),
        CheckConstraint(
            "abandon_after_days IS NULL OR (abandon_after_days >= 2 AND "
            "(remind_after_days IS NULL OR abandon_after_days > remind_after_days))",
            name="ck_organization_stale_policies_abandon",
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    artefact_type: Mapped[str] = mapped_column(String(64))
    remind_after_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    abandon_after_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    post_comment: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    abandon_reason_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("end_reason_definitions.id", ondelete="SET NULL"), nullable=True
    )


class ProjectStalePolicy(UUIDPKMixin, TimestampMixin, Base):
    """The stale thresholds one project sets for its own records; a project with none follows its nearest ancestor's rows.

    Attributes:
        project_id: The owning project.
        artefact_type / remind_after_days / abandon_after_days / post_comment / abandon_reason_id: As
            `OrganizationStalePolicy`.
    """

    __tablename__ = "project_stale_policies"
    __table_args__ = (
        UniqueConstraint("project_id", "artefact_type", name="uq_project_stale_policies_project_type"),
        CheckConstraint("remind_after_days IS NULL OR remind_after_days >= 1", name="ck_project_stale_policies_remind"),
        CheckConstraint(
            "abandon_after_days IS NULL OR (abandon_after_days >= 2 AND "
            "(remind_after_days IS NULL OR abandon_after_days > remind_after_days))",
            name="ck_project_stale_policies_abandon",
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    artefact_type: Mapped[str] = mapped_column(String(64))
    remind_after_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    abandon_after_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    post_comment: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    abandon_reason_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("end_reason_definitions.id", ondelete="SET NULL"), nullable=True
    )


class RecordStaleReminder(UUIDPKMixin, TimestampMixin, Base):
    """The reminder sent for one record of a working state.

    Attributes:
        artefact_type / artefact_id: The record.
        project_id / organization_id: The owner of the record (exactly one is set).
        activity_at: The instant of the record's last activity (UTC) when the reminder was sent; a later activity makes the
            record eligible for a new reminder.
        reminded_at: When the reminder was sent (UTC).
    """

    __tablename__ = "record_stale_reminders"
    __table_args__ = (
        UniqueConstraint("artefact_type", "artefact_id", name="uq_record_stale_reminders_record"),
        CheckConstraint(
            "(project_id IS NOT NULL) <> (organization_id IS NOT NULL)", name="ck_record_stale_reminders_one_owner"
        ),
    )

    artefact_type: Mapped[str] = mapped_column(String(64))
    artefact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True
    )
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reminded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
