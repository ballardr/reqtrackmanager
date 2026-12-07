"""
Module: models.managed_grant

Records of the group access a registered requirement owns in a project (`services.managed_grants`).

Responsibilities:
- `ManagedGrant`: one thing a requirement holds in one project, either the presence of a group (which locks it) or one
  role of that group. The role itself stays an ordinary row of the role tables, so permission resolution never reads
  this table.
- `ManagedProjectGroup`: which project group a requirement that defines its own group uses in one project. It outlives
  the grants, so the group is found again when the requirement applies once more.

Design decisions:
- `requirement_id` and `source_id` have no foreign key: the requirement is a module's row, and a record whose
  requirement is gone is what tells the reconciliation to withdraw.
- `group_id` has no foreign key because it names either an organisation group or a project group; a deleted group's
  records are removed by the next reconciliation.
- `preexisting` marks a role that was granted before the requirement took it over, so withdrawal keeps it.
"""

from __future__ import annotations

import uuid

from sqlalchemy import Boolean, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.lookup_cache import RequestCached
from app.models.base import TimestampMixin, UUIDPKMixin

SOURCE_NAME_MAX_LENGTH = 200


class ManagedGrant(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """One group presence or group role a requirement holds in a project.

    Attributes:
        project_id: The project.
        source_key: The registered provider (`<module key>:<provider key>`).
        requirement_id: The provider's requirement.
        source_name: The name shown to people (for example the governance profile).
        group_type: `org_group` or `project_group`.
        group_id: The group.
        kind: `group` (presence), `project`, `module` or `custom`.
        role_key: The role within its kind (`modules.seams.ApproverRole.key`); empty for `group`.
        preexisting: The role row existed before the requirement did.
    """

    __tablename__ = "managed_grants"
    __table_args__ = (
        UniqueConstraint(
            "project_id", "source_key", "requirement_id", "group_type", "group_id", "kind", "role_key",
            name="uq_managed_grants",
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    source_key: Mapped[str] = mapped_column(String(100))
    requirement_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    source_name: Mapped[str] = mapped_column(String(SOURCE_NAME_MAX_LENGTH))
    group_type: Mapped[str] = mapped_column(String(16))
    group_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    role_key: Mapped[str] = mapped_column(String(200), default="")
    preexisting: Mapped[bool] = mapped_column(Boolean, default=False)


class ManagedProjectGroup(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """The project group a requirement uses in a project.

    Attributes:
        project_id: The project.
        source_key: The registered provider.
        source_id: The provider's grouping of requirements (the governance profile), used to find the group again when
            a requirement is removed and added back under the same name.
        requirement_id: The requirement.
        requested_name: The name the requirement asked for, which differs from the group's own when that was taken.
        project_group_id: The group. The row is removed with it.
    """

    __tablename__ = "managed_project_groups"
    __table_args__ = (
        UniqueConstraint("project_id", "source_key", "requirement_id", name="uq_managed_project_groups_requirement"),
        UniqueConstraint("project_group_id", name="uq_managed_project_groups_group"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    source_key: Mapped[str] = mapped_column(String(100))
    source_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    requirement_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    requested_name: Mapped[str] = mapped_column(String(255))
    project_group_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("project_groups.id", ondelete="CASCADE")
    )
