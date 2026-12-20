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

    Transition enforcement (Draft -> Proposed -> Under Review -> Approved,
    with Rejected reachable from Proposed/Under Review and Withdrawn only
    reachable from Approved) is the service layer's responsibility, not this
    enum's. The legacy value `superseded` is read as `withdrawn`.
    """

    DRAFT = "draft"
    PROPOSED = "proposed"
    UNDER_REVIEW = "under_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"

    @classmethod
    def _missing_(cls, value: object) -> DecisionStatus | None:
        """Reads the legacy value `superseded` as Withdrawn."""
        return cls.WITHDRAWN if value == "superseded" else None
