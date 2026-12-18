"""
Module: modules.decisions.models

Decision Management's data model: `DecisionTypeDefinition` (the organisation's type list) with
`ProjectDecisionType` (a project's view of it), `DecisionTemplateDefinition` (org-scoped creation-time guidance
preset), `Decision` (`unique_code` uses the registered `"decision"` type) and
the module-local `DecisionFile`, which only ever targets a `Decision`. A decision's comments are the
shared `record_comments` rows (`services.record_comments`).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.lookup_cache import RequestCached
from app.models.base import TimestampMixin, UUIDPKMixin, str_enum
from app.models.principal import principal_check_constraint, principal_id_column, principal_type_column
from app.modules.decisions.enums import DecisionStatus


class DecisionTypeDefinition(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """The organisation's base Decision type list (Architecture, Design, ... by default) every project in the
    organisation sees; a project renames, reorders, disables, hides or adds to it (`ProjectDecisionType`).

    Attributes:
        organization_id: The owning organisation.
        name: Display name, unique per organisation.
        sort_order: Display/picker order.
        is_active: Soft-disable: an inactive type drops out of every project's effective list without being deleted.
    """

    __tablename__ = "decision_type_definitions"
    __table_args__ = (UniqueConstraint("organization_id", "name", name="uq_decision_type_definitions_org_name"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(100))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class ProjectDecisionType(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """A project's view of one Decision type: an organisation type (a passthrough, with an optional rename, reorder or
    disable) or a type of the project's own. A Decision references this row.

    Attributes:
        project_id: The owning project.
        org_type_id: The organisation type this row stands for, or `NULL` for a project-local type.
        name_override: Replaces the organisation type's name here; the type's only name when `org_type_id` is `NULL`
            (enforced by a CHECK).
        display_order_override: Replaces the organisation type's `sort_order` here.
        is_enabled: Whether the type is offered when creating a Decision here.
    """

    __tablename__ = "project_decision_types"
    __table_args__ = (
        UniqueConstraint("project_id", "org_type_id", name="uq_project_decision_types_project_org_type"),
        CheckConstraint(
            "org_type_id IS NOT NULL OR name_override IS NOT NULL", name="ck_project_decision_types_local_has_name"
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"))
    org_type_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("decision_type_definitions.id", ondelete="SET NULL"), nullable=True
    )
    name_override: Mapped[str | None] = mapped_column(String(100), nullable=True)
    display_order_override: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class DecisionTemplateDefinition(UUIDPKMixin, TimestampMixin, RequestCached, Base):
    """An org-managed Decision Template: per-field guidance text applied to a
    new Decision's free-text fields at creation time (not referenced afterwards).

    Attributes:
        organization_id: The owning organisation.
        name: Display name, unique within the organisation.
        description: One-line explanation shown in the template picker.
        context_prompt / options_considered_prompt / chosen_option_prompt /
            rationale_prompt / consequences_prompt / assumptions_prompt /
            constraints_prompt: Guidance text for the matching `Decision`
            field, applied verbatim when the template is picked. Any may be
            `NULL` where the format has no such section.
        sort_order: Picker order among the organisation's templates.
    """

    __tablename__ = "decision_template_definitions"
    __table_args__ = (UniqueConstraint("organization_id", "name"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    context_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    options_considered_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    chosen_option_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    rationale_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    consequences_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    assumptions_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    constraints_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class Decision(UUIDPKMixin, TimestampMixin, Base):
    """A formally recorded decision (§13/10.3).

    Attributes:
        project_id: The owning project.
        unique_code: Project-scoped identifier (e.g. `"DEC-003"`), from
            `services.sequences.generate_unique_code`.
        title: Short display title.
        decision_type_id: FK to `ProjectDecisionType` (the project's row for the type).
        status: Lifecycle state (`DecisionStatus`).
        decision_date: Date the decision was made, which may precede approval.
        decision_maker_type / decision_maker_id: Optional principal (user,
            organisation group or project group) who made or is expected to
            make the decision; distinct from the `decision_approver` role,
            which controls who may approve.
        owner_type / owner_id: Mandatory principal that maintains the record.
            The id has no foreign key (see `models.principal`);
            `services.principals.validate_principal` checks it on write and
            `module.py`'s `principal_references` guard group deletion.
        decision_statement / context / options_considered / chosen_option /
            rationale / consequences / assumptions / constraints: Markdown
            free-text fields; rationale and consequences are separate (§13/10.3).
        document: The decision written out in full, in Markdown, beside the
            structured fields; content-locked with them once approved or superseded.
        creator_id: Who created this record.
        is_archived / archived_at / archived_by: Soft-delete.
    """

    __tablename__ = "decisions"
    __table_args__ = (
        UniqueConstraint("project_id", "unique_code"),
        principal_check_constraint("owner"),
        principal_check_constraint("decision_maker", nullable=True),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"))
    unique_code: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(300))
    decision_statement: Mapped[str] = mapped_column(Text)
    decision_type_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("project_decision_types.id")
    )
    status: Mapped[DecisionStatus] = mapped_column(str_enum(DecisionStatus, 20), default=DecisionStatus.DRAFT)
    decision_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    decision_maker_type: Mapped[str | None] = principal_type_column(nullable=True)
    decision_maker_id: Mapped[uuid.UUID | None] = principal_id_column(nullable=True)
    owner_type: Mapped[str] = principal_type_column()
    owner_id: Mapped[uuid.UUID] = principal_id_column()
    context: Mapped[str | None] = mapped_column(Text, nullable=True)
    options_considered: Mapped[str | None] = mapped_column(Text, nullable=True)
    chosen_option: Mapped[str | None] = mapped_column(Text, nullable=True)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    consequences: Mapped[str | None] = mapped_column(Text, nullable=True)
    assumptions: Mapped[str | None] = mapped_column(Text, nullable=True)
    constraints: Mapped[str | None] = mapped_column(Text, nullable=True)
    document: Mapped[str | None] = mapped_column(Text, nullable=True)
    creator_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    archived_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)


class DecisionFile(UUIDPKMixin, Base):
    """Links a directly-uploaded file to a `Decision` — module-local
    analogue of `RequirementFile` (a direct attachment, as opposed to a
    file attached to one discussion comment)."""

    __tablename__ = "decision_files"
    __table_args__ = (UniqueConstraint("decision_id", "file_id"),)

    decision_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("decisions.id", ondelete="CASCADE"))
    file_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("file_assets.id", ondelete="CASCADE"))
    linked_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
