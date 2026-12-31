"""
Module: modules.product_feedback.enums

Product Feedback's own vocabulary, kept in this package rather than core.
"""

from __future__ import annotations

import enum

from app.models.external_reference import ExternalReferenceRole


class EnhancementRequestStatus(str, enum.Enum):
    """Lifecycle states of an `EnhancementRequest`.

    `NEW -> UNDER_REVIEW -> ACCEPTED -> COMPLETED` is the main line. `REJECTED` (a reason is mandatory) is the other
    outcome; a request merged into a canonical one is also `REJECTED`, with the canonical request as its successor and an
    `EnhancementRequestMerge` row, never by a direct transition. An Accepted request can be `WITHDRAWN` and a New or Under review one
    `ABANDONED` (`services.withdrawal`). The legal moves are `service.ALLOWED_TRANSITIONS`. The values `delivered`, `declined` and
    `duplicate` are accepted on input as `COMPLETED`, `REJECTED` and `REJECTED`.
    """

    NEW = "new"
    UNDER_REVIEW = "under_review"
    ACCEPTED = "accepted"
    COMPLETED = "completed"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"
    ABANDONED = "abandoned"

    @classmethod
    def _missing_(cls, value: object) -> EnhancementRequestStatus | None:
        """Accepts the values an earlier release stored or exported."""
        return {"delivered": cls.COMPLETED, "declined": cls.REJECTED, "duplicate": cls.REJECTED}.get(str(value))


class EnhancementRequestScope(str, enum.Enum):
    """Which tier owns a request: a project, or the organisation itself (its inbox)."""

    ORGANIZATION = "organization"
    PROJECT = "project"


class SubmissionPolicy(str, enum.Enum):
    """Who may submit a request in a project: any member who can see the list, or only a triager."""

    MEMBERS = "members"
    TRIAGERS = "triagers"


#: What a request's external reference is: the ticket it came from (`ORIGIN`), or the one where it is delivered
#: (`DELIVERY`). The enum is the shared one, so the role a request chooses is the role every record type has.
ExternalRefRole = ExternalReferenceRole
