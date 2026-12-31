"""
Module: services.sensitivity

How far the weight of one criterion can move before the result of a weighted assessment changes.

Responsibilities: `sensitivity`, for every weighted criterion, the shares of the total weight at which a set of leading items
stops being ahead of all the others, while the other criteria keep their proportions to each other.

Design decisions:
- Pure and in floating point: a result is a threshold to read, never a stored score. The browser holds the same calculation
  and both are held to `frontend/src/utils/assessmentCases.json`.
- With the share `t` of one criterion moving and the rest in proportion, every item's total is a straight line in `t`, so the
  lead of the set (its lowest total less the highest of the others) is concave. Each threshold is found by stepping from the
  end of the range to the crossing of the two lines that decide it there; a step costs one pass over the items, so the time
  does not depend on how many items lead.
- The threshold is the share at which an outside item draws level; beyond it that item is ahead.
- A criterion that carries all the weight has no other weights to keep in proportion, so nothing it does changes the result.

Dependencies: none.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

#: Differences smaller than this are not a lead: the precision at which `services.assessment` compares totals.
_LEVEL = 1e-6
#: Shares are given to this many decimal places of a percentage point.
_PLACES = 6


@dataclass(frozen=True)
class CriterionSensitivity:
    """What moving one criterion's weight does to the result. Shares are percentages of the total weight.

    Attributes:
        criterion: The criterion.
        share: Its present share.
        lower: The share at or below which the result changes, or `None` when lowering it to zero changes nothing.
        lower_item: The item that draws level there.
        upper: The share at or above which the result changes, or `None` when raising it to 100 changes nothing.
        upper_item: The item that draws level there.
        change: The smaller of the two moves, in percentage points and negative for a reduction; `None` when no change of
            this weight alters the result, and 0 when the lead is already shared.
    """

    criterion: str
    share: float
    lower: float | None
    lower_item: str | None
    upper: float | None
    upper_item: str | None
    change: float | None


def _threshold(
    leading: Sequence[tuple[float, float]], others: Sequence[tuple[float, float]], names: Sequence[str], start: float,
) -> tuple[float, str] | None:
    """The first share, coming back from `start`, at which the leading lines are level with the others.

    Args:
        leading / others: Each item's line as `(total at share 0, slope)`.
        names: The items of `others`.
        start: The end of the range to begin from: 0 or 1.

    Returns:
        The share and the item that is level, or `None` when the leaders are ahead all the way to `start`.
    """
    share, found = start, None
    for _ in range(len(leading) + len(others)):
        base, slope = min(leading, key=lambda line: line[0] + line[1] * share)
        place = max(range(len(others)), key=lambda n: others[n][0] + others[n][1] * share)
        other_base, other_slope = others[place]
        if (base + slope * share) - (other_base + other_slope * share) >= -_LEVEL or slope == other_slope:
            break
        share, found = (other_base - base) / (slope - other_slope), names[place]
    return None if found is None else (share, found)


def sensitivity(
    shares: Mapping[str, float], scores: Mapping[str, Mapping[str, float]], leading: Collection[str],
) -> list[CriterionSensitivity] | None:
    """The thresholds of every criterion for one set of leading items.

    Args:
        shares: Each weighted criterion's share of the total weight, as a percentage; they total 100.
        scores: `{item: {criterion: score}}` for the items that have a total.
        leading: The items whose lead is examined: the first-ranked one, or the recommended ones.

    Returns:
        One entry per criterion in the order of `shares`; `None` when the set is not ahead now (one of its items has no
        total, or an item outside it has a higher one), so there is no lead to lose.
    """
    if not leading or any(item not in scores for item in leading):
        return None
    inside, outside = [i for i in scores if i in leading], [i for i in scores if i not in leading]
    weights = {key: share / 100 for key, share in shares.items()}
    totals = {item: sum(weight * scores[item][key] for key, weight in weights.items()) for item in scores}
    lead = min(totals[i] for i in inside) - max((totals[i] for i in outside), default=float("-inf"))
    if lead < -_LEVEL:
        return None

    results = []
    for key, weight in weights.items():
        share = round(shares[key], _PLACES)
        rest = 1 - weight
        if not outside or rest <= _LEVEL:
            results.append(CriterionSensitivity(key, share, None, None, None, None, None))
            continue

        def line(item: str, key: str = key, weight: float = weight, rest: float = rest) -> tuple[float, float]:
            score = scores[item][key]
            base = (totals[item] - weight * score) / rest
            return base, score - base

        ahead, behind = [line(i) for i in inside], [line(i) for i in outside]
        lower, upper = _threshold(ahead, behind, outside, 0.0), _threshold(ahead, behind, outside, 1.0)
        moves = [found[0] * 100 - shares[key] for found in (lower, upper) if found is not None]
        change = min(moves, key=abs) if moves else None
        results.append(CriterionSensitivity(
            key, share,
            None if lower is None else round(lower[0] * 100, _PLACES), None if lower is None else lower[1],
            None if upper is None else round(upper[0] * 100, _PLACES), None if upper is None else upper[1],
            None if change is None else round(change, _PLACES) + 0.0,
        ))
    return results
