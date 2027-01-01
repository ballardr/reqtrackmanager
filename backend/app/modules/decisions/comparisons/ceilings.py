"""
Module: modules.decisions.comparisons.ceilings

Why a number of evaluation criteria is more than the server allows, for a comparison and for a type's template alike.

Design decisions:
- The ceilings are read from the settings at each call, so raising one takes effect at once.

Dependencies: `config`.
"""

from __future__ import annotations

from app.config import get_settings
from app.models.assessment import WeightingMethod


def pairs_problem(count: int, what: str) -> str | None:
    """Why `count` items are too many for one pairwise comparison, or `None`.

    Args:
        count: The items compared.
        what: Their name in the plural.
    """
    ceiling = get_settings().pairwise_max_items
    return f"One pairwise comparison may hold at most {ceiling:,} {what} on this server." if count > ceiling else None


def criteria_problem(criteria: int, weighted: int, method: WeightingMethod) -> str | None:
    """Why a comparison may not hold these criteria, or `None`.

    Args:
        criteria: How many there are.
        weighted: How many of them are weighted.
        method: Where their weights come from.
    """
    ceiling = get_settings().assessment_max_criteria
    if criteria > ceiling:
        return f"A comparison may hold at most {ceiling:,} evaluation criteria on this server."
    return pairs_problem(weighted, "criteria") if method is WeightingMethod.PAIRWISE else None
