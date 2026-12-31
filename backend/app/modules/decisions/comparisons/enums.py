"""
Module: modules.decisions.comparisons.enums

The lifecycle states of an options comparison and who may moderate one. The value sets of its scoring are core
(`models.assessment`).
"""

from __future__ import annotations

import enum


class ComparisonStatus(str, enum.Enum):
    """The states of an options comparison.

    `CONCLUDED` and `APPROVED` lock the content and are both in force: a project may turn the approval step off and use a
    concluded comparison as it is. Approval says that the comparison was carried out properly and covers everything in it
    (options, criteria, scores and judgements have no approval of their own); it never changes a Decision.
    """

    DRAFT = "draft"
    IN_PROGRESS = "in_progress"
    CONCLUDED = "concluded"
    APPROVED = "approved"
    WITHDRAWN = "withdrawn"
    ABANDONED = "abandoned"


class ModerationBy(str, enum.Enum):
    """Who may open independent scores and record the agreed ones.

    `EDITORS`: the moderator, and everyone who may edit the comparison. `MODERATOR`: the moderator only. Where no moderator
    is named the owner is the moderator.
    """

    EDITORS = "editors"
    MODERATOR = "moderator"
