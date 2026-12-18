"""
Module: models.engagement

Lightweight social/engagement features layered on top of the existing
discussion-thread and notification systems: a per-record subscription so a person or group can opt into
notifications for one specific record of any registered artefact type rather than only broad
per-type preferences (see services/notifications.py).
"""

from __future__ import annotations

import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin, UUIDPKMixin
from app.models.principal import principal_check_constraint, principal_id_column, principal_type_column


class Subscription(UUIDPKMixin, TimestampMixin, Base):
    """A principal's opt-in to notifications for one specific record (any registered artefact type),
    independent of their broad per-type notification preferences (`NotificationPreference`).

    A user subscribes themselves; a group is added as a watcher by a project
    manager or administrator, and means every member who can still view the
    project is a subscriber. Group membership is resolved when a notification
    is sent, so a membership change takes effect immediately and no rows
    follow it.

    Attributes:
        subscriber_type / subscriber_id: The subscribing principal (a user, an
            organisation group or a project group — `models.principal`). No
            foreign key; the service validates it on write and deleting a group
            removes its subscriptions.
        entity_type: The registered artefact type of the record (`requirement`, `decision`, ...), a plain string
            validated against the module registry as `ArtefactTag.artefact_type` is.
        entity_id: The id of the record row (no foreign key: it points into a different table per type).
        project_id / organization_id: The owner of the record (exactly one is set), so the subscription goes with
            its project or organisation and is removed when a person loses access to it.
    """

    __tablename__ = "subscriptions"
    __table_args__ = (
        UniqueConstraint("subscriber_type", "subscriber_id", "entity_type", "entity_id", name="uq_subscriptions_subscriber_entity"),
        principal_check_constraint("subscriber"),
        CheckConstraint("(project_id IS NOT NULL) <> (organization_id IS NOT NULL)", name="ck_subscriptions_one_owner"),
        Index("ix_subscriptions_entity", "entity_type", "entity_id"),
    )

    subscriber_type: Mapped[str] = principal_type_column()
    subscriber_id: Mapped[uuid.UUID] = principal_id_column()
    entity_type: Mapped[str] = mapped_column(String(64))
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True
    )
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True
    )
