"""
Module: modules.decisions.comparisons.enums

The lifecycle states of an options comparison. The value sets of its scoring are core (`models.assessment`).
"""

from __future__ import annotations

import enum


class ComparisonStatus(str, enum.Enum):
    """The states of an options comparison.

    `CONCLUDED` and `APPROVED` lock the content. Approval says that the comparison was carried out properly; it never
    changes a Decision.
    """

    DRAFT = "draft"
    IN_PROGRESS = "in_progress"
    CONCLUDED = "concluded"
    APPROVED = "approved"
    ABANDONED = "abandoned"
