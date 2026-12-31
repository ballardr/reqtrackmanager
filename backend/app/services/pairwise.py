"""
Module: services.pairwise

Pairwise comparison (the Analytic Hierarchy Process): turns judgements of the form "this item matters more than that one,
by this much" into weights, and says how far the judgements agree with each other.

Responsibilities:
- `evaluate`: weights, order, consistency, conflicting judgements, close neighbours and the next question for a set of
  items, from any number of judgements.
- `to_percentages`: weights as percentages that total exactly 100.

Design decisions:
- Pure: no database, request or settings access. A caller passes the ceiling on the number of items
  (`Settings.pairwise_max_items`), because the calculation grows with the cube of it.
- Weights are the logarithmic least-squares solution. It equals the normalised geometric means of the rows when every pair
  is judged, and also works on a partial set as soon as the judgements connect every item.
- A judgement names the preferred item and a whole strength from 1 to 9, so it is stored and read exactly.
- Every comparison of calculated numbers rounds first and then falls back on the items' given order, so the Python and
  TypeScript (`frontend/src/utils/pairwise.ts`) engines choose the same question. Both are tested against
  `frontend/src/utils/pairwiseCases.json`; change them together.
- The consistency ratio is given for a complete set of 3 to 15 items only, the range of the published reference values.

Dependencies: the standard library only.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

#: The nine-point scale: the strength of a judgement and what it means.
STRENGTH_LABELS: dict[int, str] = {
    1: "Equal", 2: "Equal to moderately more", 3: "Moderately more", 4: "Moderately to strongly more", 5: "Strongly more",
    6: "Strongly to very strongly more", 7: "Very strongly more", 8: "Very strongly to extremely more", 9: "Extremely more",
}
DEFAULT_MAX_ITEMS = 200
#: The usual limit of the consistency ratio.
CONSISTENCY_LIMIT = 0.10
MAX_CONFLICTS = 5

#: Saaty's mean consistency index of random judgements, by number of items.
_RANDOM_INDEX = {
    3: 0.58, 4: 0.90, 5: 1.12, 6: 1.24, 7: 1.32, 8: 1.41, 9: 1.45, 10: 1.49, 11: 1.51, 12: 1.48, 13: 1.56, 14: 1.57, 15: 1.59,
}
#: A judgement conflicts with the result when it differs from it by this factor or more.
_CONFLICT_FACTOR = math.log(2)
#: An unjudged pair of neighbours is close when one answer of "Moderately more" against their order would reverse it.
_CLOSE_ANSWER = math.log(3)
_ROUND = 9


class PairwiseError(ValueError):
    """The items or judgements cannot be evaluated; the message says why in terms a person can act on."""


@dataclass(frozen=True)
class Judgement:
    """One answer: `preferred` matters `strength` times as much as `other` (1 to 9; 1 is equal)."""

    preferred: str
    other: str
    strength: int


@dataclass(frozen=True)
class Conflict:
    """A judgement that disagrees with the result.

    Attributes:
        judgement: The judgement.
        implied: How many times as much `preferred` matters as `other` according to all judgements together (below 1
            when they favour `other`).
    """

    judgement: Judgement
    implied: float


@dataclass(frozen=True)
class Question:
    """The next most useful pair to judge.

    Attributes:
        first / second: The items, in their given order, so the question does not suggest an answer.
        reason: `connect` (no result without it), `close` (it could reverse two neighbours), `conflict` (it checks a
            conflicting judgement) or `refine` (it makes the weights more certain).
    """

    first: str
    second: str
    reason: str


@dataclass(frozen=True)
class PairwiseResult:
    """What a set of judgements says.

    Attributes:
        weights: Each item's share, totalling 1, or `None` until the judgements connect every item.
        order: The items from the greatest weight to the least (empty while not connected).
        missing: The items not yet connected to the largest group of compared items.
        judged / total: How many of the possible pairs are judged.
        consistency_ratio: For a complete set of 3 to 15 items, else `None`.
        conflicts: The judgements that disagree most with the result, the worst first.
        close: Neighbours in the order that one more answer could reverse.
        settled: Whether there is a result with no close neighbours.
        next_question: The next pair to judge, or `None` when every pair is judged.
    """

    weights: dict[str, float] | None
    order: list[str]
    missing: list[str]
    judged: int
    total: int
    consistency_ratio: float | None = None
    conflicts: list[Conflict] = field(default_factory=list)
    close: list[tuple[str, str]] = field(default_factory=list)
    settled: bool = False
    next_question: Question | None = None


@dataclass(frozen=True)
class _Group:
    """A connected group of items: `members` (ascending), log weights by item, the order, and the resistance matrix."""

    members: list[int]
    log_weight: dict[int, float]
    order: list[int]
    inverse: list[list[float]]
    position: dict[int, int]

    def resistance(self, a: int, b: int) -> float:
        """How uncertain the difference between two members is: 1 for a single judgement, less when others support it."""
        i, j = self.position[a], self.position[b]
        return self.inverse[i][i] + self.inverse[j][j] - 2 * self.inverse[i][j]


def _checked(
    items: Sequence[str], judgements: Sequence[Judgement], max_items: int,
) -> dict[tuple[int, int], tuple[float, Judgement]]:
    """Validates the input and indexes the judgements.

    Returns:
        `(lower index, higher index) -> (log of how much more the lower one matters, the judgement)`.

    Raises:
        PairwiseError: See `evaluate`.
    """
    if not items:
        raise PairwiseError("Pairwise comparison needs at least one item.")
    if len(items) > max_items:
        raise PairwiseError(
            f"Pairwise comparison takes at most {max_items} items on this server (PAIRWISE_MAX_ITEMS); {len(items)} were given.")
    index = {item: i for i, item in enumerate(items)}
    if len(index) != len(items):
        raise PairwiseError("An item is listed twice.")
    edges: dict[tuple[int, int], tuple[float, Judgement]] = {}
    for judgement in judgements:
        for name in (judgement.preferred, judgement.other):
            if name not in index:
                raise PairwiseError(f"A judgement names an item that is not compared: {name}.")
        a, b = index[judgement.preferred], index[judgement.other]
        if a == b:
            raise PairwiseError(f"An item cannot be compared with itself: {judgement.preferred}.")
        if type(judgement.strength) is not int or judgement.strength not in STRENGTH_LABELS:
            raise PairwiseError("The strength of a judgement is a whole number from 1 (equal) to 9 (extremely more).")
        pair = (min(a, b), max(a, b))
        if pair in edges:
            raise PairwiseError(f"The pair {items[pair[0]]} and {items[pair[1]]} is judged twice.")
        value = math.log(judgement.strength)
        edges[pair] = (value if a < b else -value, judgement)
    return edges


def _components(count: int, pairs: Sequence[tuple[int, int]]) -> list[list[int]]:
    """The connected groups of items, the largest first (then by lowest item)."""
    neighbours: list[list[int]] = [[] for _ in range(count)]
    for a, b in pairs:
        neighbours[a].append(b)
        neighbours[b].append(a)
    seen: set[int] = set()
    groups = []
    for start in range(count):
        if start in seen:
            continue
        seen.add(start)
        group, stack = [start], [start]
        while stack:
            for other in neighbours[stack.pop()]:
                if other not in seen:
                    seen.add(other)
                    group.append(other)
                    stack.append(other)
        groups.append(sorted(group))
    return sorted(groups, key=lambda g: (-len(g), g[0]))


def _inverse(matrix: list[list[float]]) -> list[list[float]]:
    """The inverse of a symmetric positive definite matrix (Gauss-Jordan; no pivoting is needed for one)."""
    size = len(matrix)
    rows = [[*row, *(1.0 if i == j else 0.0 for j in range(size))] for i, row in enumerate(matrix)]
    for i in range(size):
        pivot = rows[i][i]
        lead = rows[i] = [value / pivot for value in rows[i]]
        for k in range(size):
            factor = rows[k][i]
            if k != i and factor != 0.0:
                rows[k] = [value - factor * other for value, other in zip(rows[k], lead, strict=True)]
    return [row[size:] for row in rows]


def _solve(members: list[int], edges: Mapping[tuple[int, int], tuple[float, Judgement]]) -> _Group:
    """The least-squares log weights of one connected group (mean zero)."""
    size = len(members)
    position = {item: i for i, item in enumerate(members)}
    laplacian = [[0.0] * size for _ in range(size)]
    totals = [0.0] * size
    for (a, b), (value, _) in edges.items():
        if a not in position:
            continue
        i, j = position[a], position[b]
        laplacian[i][i] += 1
        laplacian[j][j] += 1
        laplacian[i][j] -= 1
        laplacian[j][i] -= 1
        totals[i] += value
        totals[j] -= value
    # The first member is held at zero, which makes the remaining equations solvable; its row and column are zero.
    reduced = _inverse([row[1:] for row in laplacian[1:]])
    inverse = [[0.0] * size, *([0.0, *row] for row in reduced)]
    raw = [math.fsum(g * t for g, t in zip(row, totals, strict=True)) for row in inverse]
    mean = math.fsum(raw) / size
    log_weight = {item: raw[i] - mean for i, item in enumerate(members)}
    order = sorted(members, key=lambda item: (-round(log_weight[item], _ROUND), item))
    return _Group(members, log_weight, order, inverse, position)


def _consistency_ratio(count: int, edges: Mapping[tuple[int, int], tuple[float, Judgement]]) -> float | None:
    """Saaty's consistency ratio of a complete set (the principal eigenvalue by power iteration), or `None`."""
    if count not in _RANDOM_INDEX or len(edges) != count * (count - 1) // 2:
        return None
    matrix = [[1.0] * count for _ in range(count)]
    for (a, b), (value, _) in edges.items():
        matrix[a][b] = math.exp(value)
        matrix[b][a] = math.exp(-value)
    vector = [1 / count] * count
    eigenvalue = float(count)
    for _ in range(1000):
        product = [math.fsum(m * v for m, v in zip(row, vector, strict=True)) for row in matrix]
        total = math.fsum(product)
        vector = [value / total for value in product]
        done = abs(total - eigenvalue) < 1e-13
        eigenvalue = total
        if done:
            break
    return max(0.0, (eigenvalue - count) / (count - 1) / _RANDOM_INDEX[count])


def _conflicts(
    items: Sequence[str], group: _Group, edges: Mapping[tuple[int, int], tuple[float, Judgement]], ratio: float | None,
) -> list[tuple[tuple[int, int], Conflict]]:
    """The judgements that differ most from the result, the worst first. A set over the consistency limit always names one."""
    ranked = sorted(
        ((round(abs(value - (group.log_weight[a] - group.log_weight[b])), _ROUND), (a, b)) for (a, b), (value, _) in edges.items()),
        key=lambda entry: (-entry[0], entry[1]),
    )
    named = [pair for size, pair in ranked if size >= _CONFLICT_FACTOR][:MAX_CONFLICTS]
    if not named and ratio is not None and ratio > CONSISTENCY_LIMIT:
        named = [ranked[0][1]]
    found = []
    for a, b in named:
        judgement = edges[(a, b)][1]
        difference = group.log_weight[a] - group.log_weight[b]
        found.append(((a, b), Conflict(judgement, math.exp(difference if judgement.preferred == items[a] else -difference))))
    return found


def _next_in_result(
    items: Sequence[str], group: _Group, edges: Mapping[tuple[int, int], tuple[float, Judgement]],
    close: list[tuple[int, int]], conflicts: list[tuple[int, int]],
) -> Question | None:
    """The next question once every item is connected; see `Question.reason` for the order of preference."""
    def ask(a: int, b: int, reason: str) -> Question:
        return Question(items[min(a, b)], items[max(a, b)], reason)

    def least_known(pairs: list[tuple[int, int]]) -> tuple[int, int]:
        return min(pairs, key=lambda p: (-round(group.resistance(*p), _ROUND), p))

    if close:
        # The pair most easily reversed: the smallest difference for its uncertainty.
        a, b = min(close, key=lambda p: round((group.log_weight[p[0]] - group.log_weight[p[1]]) / group.resistance(*p), _ROUND))
        return ask(a, b, "close")
    count = len(items)
    unjudged = [(a, b) for a in range(count) for b in range(a + 1, count) if (a, b) not in edges]
    if not unjudged:
        return None
    for pair in conflicts:
        related = [p for p in unjudged if p[0] in pair or p[1] in pair]
        if related:
            return ask(*least_known(related), "conflict")
    neighbours = {(min(p), max(p)) for p in zip(group.order, group.order[1:], strict=False)}
    return ask(*least_known([p for p in unjudged if p in neighbours] or unjudged), "refine")


def evaluate(items: Sequence[str], judgements: Sequence[Judgement], *, max_items: int = DEFAULT_MAX_ITEMS) -> PairwiseResult:
    """Calculates what a set of pairwise judgements says about the items.

    Args:
        items: The keys of the items compared, in the order they are listed (the final tie-breaker).
        judgements: At most one per pair, in any order.
        max_items: The most items accepted.

    Returns:
        The result. Its `weights` are `None` until the judgements connect every item; `missing` then names the rest.

    Raises:
        PairwiseError: For no items, too many, a repeated one; a judgement of an unknown item, of an item with itself, of
            a pair already judged, or with a strength that is not a whole number from 1 to 9.
    """
    edges = _checked(items, judgements, max_items)
    count = len(items)
    total = count * (count - 1) // 2
    components = _components(count, list(edges))
    if len(components) > 1:
        # The middle of each group's order says most about where the other group belongs.
        middle = [
            group.order[(len(group.order) - 1) // 2] for group in (_solve(members, edges) for members in components[:2])
        ]
        return PairwiseResult(
            weights=None, order=[], missing=[items[i] for i in sorted(i for g in components[1:] for i in g)],
            judged=len(edges), total=total,
            next_question=Question(items[min(middle)], items[max(middle)], "connect"),
        )
    group = _solve(components[0], edges)
    top = max(group.log_weight.values())
    scaled = {i: math.exp(group.log_weight[i] - top) for i in group.members}
    whole = math.fsum(scaled.values())
    ratio = _consistency_ratio(count, edges)
    conflicts = _conflicts(items, group, edges, ratio)
    close = [
        (a, b) for a, b in zip(group.order, group.order[1:], strict=False)
        if (min(a, b), max(a, b)) not in edges
        and round(group.log_weight[a] - group.log_weight[b] - group.resistance(a, b) * _CLOSE_ANSWER, _ROUND) < 0
    ]
    return PairwiseResult(
        weights={items[i]: scaled[i] / whole for i in group.members},
        order=[items[i] for i in group.order], missing=[], judged=len(edges), total=total,
        consistency_ratio=ratio, conflicts=[conflict for _, conflict in conflicts],
        close=[(items[a], items[b]) for a, b in close], settled=not close,
        next_question=_next_in_result(items, group, edges, close, [pair for pair, _ in conflicts]),
    )


def to_percentages(weights: Mapping[str, float], decimals: int = 1) -> dict[str, float]:
    """Rounds weights to percentages that total exactly 100 (the largest remainders are rounded up).

    Args:
        weights: Shares that total 1.
        decimals: Decimal places kept.

    Returns:
        The percentage of each item, never below one unit of the last place, so no item is rounded away.
    """
    scale = 10 ** decimals
    units = 100 * scale
    keys = list(weights)
    exact = [weights[key] * units for key in keys]
    # Rounding first keeps a value that is a whole number of units from falling one short through a binary fraction.
    given = [max(1, math.floor(round(value, 6))) for value in exact]
    remaining = units - sum(given)
    while remaining != 0:
        step = 1 if remaining > 0 else -1
        candidates = [i for i in range(len(keys)) if step > 0 or given[i] > 1]
        chosen = min(candidates, key=lambda i: (round(step * (given[i] - exact[i]), 6), i))
        given[chosen] += step
        remaining -= step
    return {key: given[i] / scale for i, key in enumerate(keys)}
