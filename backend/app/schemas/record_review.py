"""Pydantic types of the record review API (`routers.record_reviews`): the review date of a record of any type that has one."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel

from app.schemas.principal import PrincipalOut, PrincipalRef


class RecordReviewSet(BaseModel):
    """Makes a record's review date and reviewer exactly these.

    Attributes:
        review_date: When the record is next due for review, `None` for none.
        reviewer: The user or group that reviews it, `None` for none.
    """

    review_date: date | None = None
    reviewer: PrincipalRef | None = None


class RecordReviewRecord(BaseModel):
    """Records that a record was reviewed.

    Attributes:
        note: What the review found (up to 500 characters), optional.
        next_review_date: When the next review is due, `None` for none; it must be in the future.
    """

    note: str | None = None
    next_review_date: date | None = None


class RecordReviewOut(BaseModel):
    """A record's review, with what the caller may do with it.

    Attributes:
        supported: Whether the record's type has a review date in this project; the rest is empty when it does not.
        review_date: When the record is next due for review.
        reviewer: Who reviews it.
        overdue: Whether the date has passed on the caller's day.
        last_reviewed_at / last_reviewed_by / last_review_note: The last review recorded.
        interval_days: The longest gap the review policy allows between reviews, `None` for no limit.
        organization_id: The organisation of the record, for the picker of users and groups.
        can_edit: Whether the caller may change the date and reviewer.
        can_record: Whether the caller may record a review.
    """

    supported: bool = True
    review_date: date | None = None
    reviewer: PrincipalOut | None = None
    overdue: bool = False
    last_reviewed_at: datetime | None = None
    last_reviewed_by: PrincipalOut | None = None
    last_review_note: str | None = None
    interval_days: int | None = None
    organization_id: UUID | None = None
    can_edit: bool = False
    can_record: bool = False


class ReviewTypesOut(BaseModel):
    """The record types a project can give a review date.

    Attributes:
        types: The registered artefact type keys, in name order.
    """

    types: list[str]
