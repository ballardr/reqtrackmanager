"""
Module: modules.decisions.comparisons.enums

The lifecycle states of an options comparison, who may moderate one, and how a concluded version ends. The value sets of its scoring are core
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


class VersionEnd(str, enum.Enum):
    """Why a concluded version is no longer the comparison's present conclusion.

    `RETURNED`: an approver did not accept it. `REOPENED`: an editor reopened the comparison because something changed.
    """

    RETURNED = "returned"
    REOPENED = "reopened"
