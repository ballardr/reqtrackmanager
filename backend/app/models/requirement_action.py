"""
Module: models.requirement_action

Requirement actions: a required task (e.g. a review, a test) needed to
satisfy one or more requirements. Unlike `RequirementReview` (a single
recorded outcome tied to one requirement's scheduled review date, C-R-07),
a `RequirementAction` has its own first-class, project-scoped identity —
its own `unique_code` (mirroring `Requirement.unique_code`) — so a single
action can be linked from multiple requirements via an untyped
`ArtefactLink` row (`models.relationship`, `source_type=
ArtefactType.REQUIREMENT_ACTION`) instead of being owned by exactly one.
Comments on an action are `RecordComment` rows of artefact type `requirement_action`, the same shared comment
tables requirements, change requests and every module record use.

An action has no outcome of its own: its results are recorded per requirement it serves
(`RequirementActionResult`). An action is never hard-deleted, only archived (`is_archived`, mirroring
`Requirement.is_archived`, C-A-06) — the same "preserve history, hide from
default views" rule this codebase already applies to requirements.

Prior to Platform Foundations, action-to-requirement
membership was its own dedicated `RequirementActionLink` join table; it was
folded into the generic polymorphic `ArtefactLink` table instead
(an untyped link, `link_type_id IS NULL`) — see `models.relationship`'s
module docstring for the full design.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin, UUIDPKMixin
from app.models.principal import principal_check_constraint, principal_id_column, principal_type_column

#: The longest note a result may carry.
RESULT_NOTE_LIMIT = 1000


class RequirementAction(UUIDPKMixin, TimestampMixin, Base):
    """A required action (e.g. review, test) needed to satisfy one or more
    requirements.

    Attributes:
        unique_code: Human-readable identifier, e.g. "ACT-003", generated
            once at creation via `Project.next_action_seq` (see
            `services/actions.py`), never reused — same convention as
            `Requirement.unique_code`.
        action_type_id: Which project-defined `ActionTypeDefinition` this
            action is.
        assignee_type / assignee_id: The principal (a user, an organisation
            group or one of the project's groups — `models.principal`)
            accountable for completing the action (mirrors the accountability
            pattern already used by requirement reviews, C-R-10); both null
            when unassigned. No foreign key;
            `services.principals.validate_principal` checks it on write and
            `CORE_PRINCIPAL_REFERENCES` guards group deletion.
        due_date: When the action is due.
        is_archived / archived_at / archived_by: Soft-delete, mirroring
            `Requirement.is_archived` (C-A-06).
    """

    __tablename__ = "requirement_actions"
    __table_args__ = (UniqueConstraint("project_id", "unique_code"), principal_check_constraint("assignee", nullable=True))

    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"))
    unique_code: Mapped[str] = mapped_column(String(64), index=True)
    action_type_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("action_type_definitions.id"))
    title: Mapped[str] = mapped_column(String(500))
    description: Mapped[str] = mapped_column(Text, default="")
    assignee_type: Mapped[str | None] = principal_type_column(nullable=True)
    assignee_id: Mapped[uuid.UUID | None] = principal_id_column(nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    creator_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    archived_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)


class RequirementActionResult(UUIDPKMixin, TimestampMixin, Base):
    """The result of an action for one requirement it serves (Passed or Failed), recorded per use.

    An action has no outcome of its own: the same action can pass for one requirement and fail for another, so the
    result belongs to the action's use by a requirement. A row with no requirement is the result of an action that serves
    none.

    Attributes:
        action_id: The action.
        requirement_id: The requirement the result is for, or `None` for an action that serves none.
        result: `passed` or `failed`.
        note: What was found, up to `RESULT_NOTE_LIMIT` characters, or `None`.
        recorded_by: The user who recorded it (kept `None` if the user is later removed).
        recorded_at: When it was recorded (UTC).
    """

    __tablename__ = "requirement_action_results"
    __table_args__ = (
        UniqueConstraint("action_id", "requirement_id", name="uq_requirement_action_results_use"),
        Index(
            "uq_requirement_action_results_unlinked", "action_id", unique=True, postgresql_where=text("requirement_id IS NULL")
        ),
    )

    action_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("requirement_actions.id", ondelete="CASCADE"), index=True
    )
    requirement_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("requirements.id", ondelete="CASCADE"), nullable=True, index=True
    )
    result: Mapped[str] = mapped_column(String(10))
    note: Mapped[str | None] = mapped_column(String(RESULT_NOTE_LIMIT), nullable=True)
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
