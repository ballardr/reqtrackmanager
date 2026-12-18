"""
Module: models.record_review

The review date of a record of any registered artefact type that is scheduled by the review engine through
`ModuleDefinition.review_dates`: when it is next due for review, who reviews it, and the review last recorded.

Responsibilities:
- `RecordReview`: one row per record, holding the schedule, the last review and the two reminder stamps.

Design decisions:
- One shared table keyed by the record type string and id, as tags, placements and subscriptions are, so a type
  needs no column of its own and an edit of the date never creates a version of an approved record.
- `artefact_type` is a plain string validated against the module registry; `artefact_id` has no foreign key (it
  points into a different table per type).
- Exactly one of `project_id` and `organization_id` is set, the owner of the record, so the row goes with its
  project or organisation, and access to the row is access to its owner.
- `review_date` is a calendar date a person chose (their own day), never an instant.
- The reminder stamps hold the due date each reminder was sent for; a reschedule changes the date, which re-arms
  both without clearing anything.
- Not Restricted-classified data (docs/soc2/policies data classification). `last_review_note` is a short plain-text
  line, under the long-text threshold.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.base import TimestampMixin, UUIDPKMixin
from app.models.principal import principal_check_constraint, principal_id_column, principal_type_column

REVIEW_NOTE_LIMIT = 500


class RecordReview(UUIDPKMixin, TimestampMixin, Base):
    """The review schedule of one record.

    Attributes:
        artefact_type / artefact_id: The record; the type is a registered artefact type.
        project_id / organization_id: The owner of the record (exactly one is set).
        review_date: When the record is next due for review, or `None` when none is scheduled.
        reviewer_type / reviewer_id: The person or group that reviews it (a principal, `models.principal`), both
            `None` when it names nobody; the review policy's default owner or the managers are told then.
        last_reviewed_at: When the last review was recorded (UTC), or `None`.
        last_reviewed_by: The user who recorded it (kept `None` if the user is later removed).
        last_review_note: What that review found, up to `REVIEW_NOTE_LIMIT` characters.
        due_notified_for / overdue_notified_for: The `review_date` the "due" and the "overdue" reminder were last
            sent for.
    """

    __tablename__ = "record_reviews"
    __table_args__ = (
        UniqueConstraint("artefact_type", "artefact_id", name="uq_record_reviews_record"),
        CheckConstraint("(project_id IS NOT NULL) <> (organization_id IS NOT NULL)", name="ck_record_reviews_one_owner"),
        principal_check_constraint("reviewer", nullable=True),
        Index("ix_record_reviews_project_due", "project_id", "artefact_type", "review_date"),
        Index("ix_record_reviews_organization_due", "organization_id", "artefact_type", "review_date"),
    )

    artefact_type: Mapped[str] = mapped_column(String(64))
    artefact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True)
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True
    )
    review_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    reviewer_type: Mapped[str | None] = principal_type_column(nullable=True)
    reviewer_id: Mapped[uuid.UUID | None] = principal_id_column(nullable=True)
    last_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    last_review_note: Mapped[str | None] = mapped_column(String(REVIEW_NOTE_LIMIT), nullable=True)
    due_notified_for: Mapped[date | None] = mapped_column(Date, nullable=True)
    overdue_notified_for: Mapped[date | None] = mapped_column(Date, nullable=True)
