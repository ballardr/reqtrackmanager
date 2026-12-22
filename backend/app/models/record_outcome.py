"""
Module: models.record_outcome

How a record of any registered artefact type ended (was withdrawn or abandoned), as one shared overlay on its end state,
and the vocabulary of reasons an end may give.

Responsibilities:
- `RecordOutcome`: one row per record in a Withdrawn or Abandoned state, or in a Rejected state that names a successor (a
  duplicate): the reason, the note, the successor, and the state and version a Reinstate restores.
- `EndReasonDefinition` and `ProjectEndReason`: the two-tier reason vocabulary (`TypeVocabulary`), free names over the closed
  reason kinds of both end kinds, one table for Withdrawn and Abandoned.

Design decisions:
- One shared table keyed by the record type string and id, as tags, placements, reviews and subscriptions are, so a type
  adds no column and no per-type table for its withdrawal reason. `artefact_id` has no foreign key (it points into a
  different table per type).
- The state is the fact (`withdrawn`, `abandoned`); the row is its overlay. The row is removed when the record is reinstated
  or restarted, and the audit event of that move carries what it held.
- The reason **kind** carries behaviour (a successor is offered for Superseded and Replaced, a note is required for Revoked,
  the automatic abandon uses Inactive); the **name** never does. The row keeps a snapshot of the name so a later rename or deletion of
  the definition does not change the history of a withdrawal.
- Exactly one of `project_id` and `organization_id` is set, the owner of the record, so the row goes with its project or
  organisation and access to the row is access to its owner.
- Not Restricted-classified data. `note` is a short plain-text line, under the long-text threshold.
"""

from __future__ import annotations

import uuid

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.lookup_cache import RequestCached
from app.models.base import TimestampMixin, UUIDPKMixin

#: The longest note a withdrawal may carry.
OUTCOME_NOTE_LIMIT = 1000


class RecordOutcome(UUIDPKMixin, TimestampMixin, Base):
    """The overlay on a Withdrawn (or duplicate-Rejected) record.

    Attributes:
        artefact_type / artefact_id: The record; the type is a registered artefact type.
        project_id / organization_id: The owner of the record (exactly one is set).
        end_kind: `withdrawn`, `abandoned`, or `rejected` for a rejection that names a successor.
        reason_definition_id: The reason name chosen (an organisation definition id or a project row id), or `None`.
        reason_kind: The closed kind of the reason (`superseded`, `retired`, `revoked`, `not_needed`, `replaced`, `inactive`,
            `other`), `None` for a rejection.
        reason_name: The reason's name as it read when it was given.
        note: Why, up to `OUTCOME_NOTE_LIMIT` characters, or `None`.
        successor_type / successor_id: The record that replaces this one, or `None`.
        previous_state: The state the record was in before, which Reinstate restores.
        previous_version_id: The version current before the move (a versioned type), or `None`.
        acted_by: The user who made the move (kept `None` if the user is later removed).

    `created_at` (the timestamp mixin) is when the withdrawal was made, the start of the reinstate window.
    """

    __tablename__ = "record_outcomes"
    __table_args__ = (
        UniqueConstraint("artefact_type", "artefact_id", name="uq_record_outcomes_record"),
        CheckConstraint("(project_id IS NOT NULL) <> (organization_id IS NOT NULL)", name="ck_record_outcomes_one_owner"),
    )

    artefact_type: Mapped[str] = mapped_column(String(64))
    artefact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True
    )
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    end_kind: Mapped[str] = mapped_column(String(16))
    reason_definition_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    reason_kind: Mapped[str | None] = mapped_column(String(16), nullable=True)
    reason_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    note: Mapped[str | None] = mapped_column(String(OUTCOME_NOTE_LIMIT), nullable=True)
    successor_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    successor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    previous_state: Mapped[str | None] = mapped_column(String(40), nullable=True)
    previous_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    acted_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class EndReasonDefinition(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """An organisation's end reason name over one closed kind.

    Attributes:
        organization_id: The owning organisation.
        name: Display name, unique per organisation.
        kind: The closed reason kind it carries (`superseded`, `retired`, `revoked`, `not_needed`, `replaced`, `inactive`,
            `other`).
        end_kind: The end kind the name is offered for (`withdrawn` or `abandoned`), or `None` for a name over `other`
            that is offered for both; fixed by `kind` for every other kind.
        sort_order: Display/picker order.
        is_active: Soft-disable; an inactive reason drops out of every project's list without being deleted.
    """

    __tablename__ = "end_reason_definitions"
    __table_args__ = (UniqueConstraint("organization_id", "name", name="uq_end_reason_definitions_org_name"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(16))
    end_kind: Mapped[str | None] = mapped_column(String(16), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class ProjectEndReason(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """A project's own view onto the end reasons: an override of one organisation reason, or a project-local one.

    Attributes:
        project_id: The owning project.
        org_type_id: The organisation reason overridden, or `NULL` for a project-local reason.
        name_override: Replaces the organisation reason's name here; the only name of a project-local reason.
        display_order_override: Replaces the organisation reason's order here.
        is_enabled: Whether the reason is offered when withdrawing or abandoning a record here.
        kind: The kind of a project-local reason; `NULL` for an override, which keeps the organisation reason's kind.
        end_kind: The end kind a project-local name over `other` is offered for (`None` for both); `NULL` for an override.
    """

    __tablename__ = "project_end_reasons"
    __table_args__ = (
        UniqueConstraint("project_id", "org_type_id", name="uq_project_end_reasons_project_org"),
        CheckConstraint(
            "(org_type_id IS NOT NULL OR (name_override IS NOT NULL AND kind IS NOT NULL))",
            name="ck_project_end_reasons_local_has_name_and_kind",
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"))
    org_type_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("end_reason_definitions.id", ondelete="SET NULL"), nullable=True
    )
    name_override: Mapped[str | None] = mapped_column(String(100), nullable=True)
    display_order_override: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    kind: Mapped[str | None] = mapped_column(String(16), nullable=True)
    end_kind: Mapped[str | None] = mapped_column(String(16), nullable=True)


class ProjectReinstateWindow(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """How many days after a withdrawal a record of the project may be reinstated.

    Attributes:
        project_id: The owning project.
        days: Days after the withdrawal; `0` means never; `NULL` means no limit.
    """

    __tablename__ = "project_reinstate_windows"
    __table_args__ = (UniqueConstraint("project_id", name="uq_project_reinstate_windows_project"),)

    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"))
    days: Mapped[int | None] = mapped_column(Integer, nullable=True)


class OrganizationReinstateWindow(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """The reinstate window an organisation sets for its projects (the organisation's own records follow it too).

    Attributes:
        organization_id: The owning organisation.
        days: Days after the withdrawal; `0` means never; `NULL` means no limit.
    """

    __tablename__ = "organization_reinstate_windows"
    __table_args__ = (UniqueConstraint("organization_id", name="uq_organization_reinstate_windows_org"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE")
    )
    days: Mapped[int | None] = mapped_column(Integer, nullable=True)

