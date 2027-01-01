"""
Module: modules.decisions.comparisons.version_marks

What happens to the present version of a comparison after it was concluded: its approval, and its end when the comparison is
returned or reopened. The content of a version is written by `versions` and never by this module.

Design decisions:
- Nothing here commits. The caller holds the lock on the comparison's row.
- A comparison that was concluded elsewhere and imported without its versions has none, and every function then does nothing.

Dependencies: `models`.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.decisions.comparisons.enums import VersionEnd
from app.modules.decisions.comparisons.models import ComparisonVersion, OptionsComparison


def current_version(db: Session, comparison: OptionsComparison) -> ComparisonVersion | None:
    """The version that is the comparison's present conclusion, or `None` when it has none."""
    return db.scalar(
        select(ComparisonVersion).where(ComparisonVersion.comparison_id == comparison.id, ComparisonVersion.ended_as.is_(None))
        .order_by(ComparisonVersion.version_number.desc()).limit(1)
    )


def next_number(db: Session, comparison: OptionsComparison) -> int:
    """The number the next version takes."""
    return (db.scalar(
        select(func.max(ComparisonVersion.version_number)).where(ComparisonVersion.comparison_id == comparison.id)
    ) or 0) + 1


def note_approval(db: Session, comparison: OptionsComparison, *, self_approved: bool) -> None:
    """Writes the comparison's approval on its present version.

    Args:
        db: Active session.
        comparison: The comparison, just approved.
        self_approved: Whether its creator approved it.
    """
    version = current_version(db, comparison)
    if version is not None:
        version.approved_at, version.approved_by_id = comparison.approved_at, comparison.approved_by_id
        version.approval_comment, version.is_self_approved = comparison.approval_comment, self_approved


def withdraw_approval(db: Session, comparison: OptionsComparison) -> None:
    """Removes the approval from the present version of a comparison that is reinstated without it."""
    version = current_version(db, comparison)
    if version is not None:
        version.approved_at = version.approved_by_id = version.approval_comment = None
        version.is_self_approved = False


def note_end(db: Session, comparison: OptionsComparison, actor_id: uuid.UUID, how: VersionEnd, reason: str, at: datetime) -> None:
    """Marks the present version as returned or reopened. It keeps its approval.

    Args:
        db: Active session.
        comparison: The comparison, back in progress.
        actor_id: Who returned or reopened it.
        how: Which of the two.
        reason: Why, in Markdown.
        at: When (UTC).
    """
    version = current_version(db, comparison)
    if version is not None:
        version.ended_as, version.ended_at, version.ended_by_id, version.ended_reason = how, at, actor_id, reason
