"""
Module: modules.decisions.enums

The vocabulary owned by Decision Management, kept in this package rather than
`app.models.enums` because these are domain concepts of this module.
"""

from __future__ import annotations

import enum


class DecisionStatus(str, enum.Enum):
    """Lifecycle states for a `Decision` (a fixed
    enum of this module's own, not a reuse of `app.models.enums.
    RequirementStatus`, whose four states don't cover approval-with-
    rejection or supersession).

    `REJECTED` and `WITHDRAWN` are real, queryable end states: a rejected or
    withdrawn Decision "remains available for historical purposes" (source
    overview §13/10.6) because it is still filterable and reportable by its
    own status. A Decision replaced by a newer one is Withdrawn with the
    reason Superseded and names its successor (`RecordOutcome`).

    Transition enforcement (Draft -> Under Review -> Approved,
    with Rejected reachable from Under Review, Abandoned from a working state and Withdrawn only
    reachable from Approved) is the service layer's responsibility, not this
    enum's. The legacy value `superseded` is read as `withdrawn`.
    """

    DRAFT = "draft"
    UNDER_REVIEW = "under_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"
    ABANDONED = "abandoned"

    @classmethod
    def _missing_(cls, value: object) -> DecisionStatus | None:
        """Reads the earlier values `superseded` as Withdrawn and `proposed` as Under review."""
        return {"superseded": cls.WITHDRAWN, "proposed": cls.UNDER_REVIEW}.get(str(value))
