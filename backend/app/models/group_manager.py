"""
Module: models.group_manager

A manager of a group: a user or a group that maintains the group's members without any other administrative right.

Design decisions:
- One table serves organisation groups and project groups, so the rules, the screens and the history are one mechanism.
  Exactly one group column and exactly one manager column are set (check constraints), so each is a real foreign key
  and a deleted user or group removes its entries without application code.
- `may_appoint` is the right to add, change and remove managers; a manager without it can only remove themselves.
- An organisation group is managed only by a user or an organisation group; a project group by a user, an
  organisation group or a group of the same project (`services.group_managers` checks the last, which a foreign key
  cannot express).
- Managing a group does not extend to the groups nested inside it: an entry names one group only.
"""

from __future__ import annotations

import uuid

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.lookup_cache import RequestCached
from app.models.base import TimestampMixin, UUIDPKMixin


class GroupManager(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """One manager entry of a group.

    Attributes:
        org_group_id: The managed organisation group, or null for a project group.
        project_group_id: The managed project group, or null for an organisation group.
        manager_user_id: A user manager, or null.
        manager_org_group_id: An organisation group as manager (its effective members manage), or null.
        manager_project_group_id: A group of the same project as manager (project groups only), or null.
        may_appoint: Whether this manager may add, change and remove managers of the group.
        appointed_by_id: Who made the entry; null for an entry made by provisioning or whose person was erased.
    """

    __tablename__ = "group_managers"
    __table_args__ = (
        CheckConstraint(
            "(org_group_id IS NOT NULL)::int + (project_group_id IS NOT NULL)::int = 1",
            name="ck_group_manager_exactly_one_group",
        ),
        CheckConstraint(
            "(manager_user_id IS NOT NULL)::int + (manager_org_group_id IS NOT NULL)::int"
            " + (manager_project_group_id IS NOT NULL)::int = 1",
            name="ck_group_manager_exactly_one_manager",
        ),
        CheckConstraint(
            "org_group_id IS NULL OR manager_project_group_id IS NULL", name="ck_group_manager_org_group_no_project_group",
        ),
        Index(
            "uq_group_manager_org_user", "org_group_id", "manager_user_id", unique=True,
            postgresql_where=text("org_group_id IS NOT NULL AND manager_user_id IS NOT NULL"),
        ),
        Index(
            "uq_group_manager_org_group", "org_group_id", "manager_org_group_id", unique=True,
            postgresql_where=text("org_group_id IS NOT NULL AND manager_org_group_id IS NOT NULL"),
        ),
        Index(
            "uq_group_manager_project_user", "project_group_id", "manager_user_id", unique=True,
            postgresql_where=text("project_group_id IS NOT NULL AND manager_user_id IS NOT NULL"),
        ),
        Index(
            "uq_group_manager_project_org_group", "project_group_id", "manager_org_group_id", unique=True,
            postgresql_where=text("project_group_id IS NOT NULL AND manager_org_group_id IS NOT NULL"),
        ),
        Index(
            "uq_group_manager_project_project_group", "project_group_id", "manager_project_group_id", unique=True,
            postgresql_where=text("project_group_id IS NOT NULL AND manager_project_group_id IS NOT NULL"),
        ),
    )

    org_group_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("org_groups.id", ondelete="CASCADE"), nullable=True, index=True
    )
    project_group_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("project_groups.id", ondelete="CASCADE"), nullable=True, index=True
    )
    manager_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    manager_org_group_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("org_groups.id", ondelete="CASCADE"), nullable=True, index=True
    )
    manager_project_group_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("project_groups.id", ondelete="CASCADE"), nullable=True, index=True
    )
    may_appoint: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    appointed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
