"""
Module: services.assessment

Calculations of a structured assessment (`models.assessment`): items assessed under criteria of several types.

Responsibilities:
- `weight_shares`, `rank_order_weights`: criteria weights as shares of their total, and weights from an order.
- `criterion_problem`: the one rule for which settings a criterion may have together.
- `counted_score`, `requires_value`, `has_value`: what a cell adds to a total, and whether it has to be, and is, filled in.
- `rank_items`: each item's total, state and rank.
- `summarise`, `score_summary`, `unanimous_result`: the evaluators' scores of one cell, for moderation.
- `pairwise_scores`: scores on the scale from pairwise weights.
- `scores_sealed`, `readable_scores`: the one rule for who may read an evaluator's scores.
- `is_provisional`, `unconfirmed`, `basis_of`, `proposal_refusal`: the standing of a value an AI client recorded, and when it may not
  be recorded.

Design decisions:
- Pure apart from `readable_scores` and `unconfirmed`, which return SQL conditions: a sealed score is never read from the
  database, so it cannot reach a total, a count or an export by a later mistake.
- An AI client's own view never replaces a person's judgement, and always says why, so a person can review it.
- Items, criteria and evaluators are plain keys, so any module's rows can be calculated.
- The weighted sum is `services.scoring.compute_score` with a model built in memory; there is no second formula.
- A missing score never counts as zero: the item is incomplete and has no rank. A failed mandatory criterion, or a score below a
  mandatory minimum, rules an item out whatever its total.
- A value is missing only where the result needs it: under a criterion that has a weight or is mandatory.
- A text or a number states a fact and never enters a total.
- A minimum is compared after rounding as a score is stored, so a derived score is judged by the figure a person reads.
- Equal totals share a rank and the next rank is skipped (1, 1, 3). Totals are compared after rounding, so a difference
  that exists only in the last digits of a division is not one.

Dependencies: `models.assessment`, `services.scoring`.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import ColumnElement, and_, func, or_, true

from app.models.assessment import JUDGED_TYPES, AssessmentResult, CriterionType, ScoreMethod, ScoringMode, ValueBasis
from app.modules.registry import ScoringModelDefinition
from app.services.scoring import compute_score

ItemState = Literal["ranked", "incomplete", "ruled_out", "passed"]

#: Totals are given, and compared, to this many decimal places.
_TOTAL_PLACES = Decimal("0.000001")
#: The decimal places of a stored score, and so of the mean of several.
_SCORE_PLACES = Decimal("0.001")


class AssessmentError(ValueError):
    """The criteria cannot be calculated; the message says why in terms a person can act on."""


@dataclass(frozen=True)
class CriterionInput:
    """One criterion as the calculation needs it.

    Attributes:
        key: Any identifier, unique among the criteria.
        type: `CriterionType`.
        weight: The stored weight, or `None` for a criterion that adds nothing to the total.
        is_mandatory: Whether an item has to meet it.
        minimum: The lowest score that meets a mandatory Scale criterion.
    """

    key: str
    type: CriterionType = CriterionType.SCALE
    weight: Decimal | None = Decimal(1)
    is_mandatory: bool = False
    minimum: Decimal | None = None


@dataclass(frozen=True)
class CellInput:
    """The value of one item under one criterion, of which the criterion's type uses one field. A text is known only to be there,
    because no calculation reads it."""

    score: Decimal | None = None
    result: AssessmentResult | None = None
    number: Decimal | None = None
    has_text: bool = False


@dataclass(frozen=True)
class ItemResult:
    """What the assessment says about one item.

    Attributes:
        key: The item.
        state: `ranked`; `incomplete` (a value the result needs is missing, or no criterion is mandatory or has a
            weight); `ruled_out` (a mandatory criterion is not met); `passed` (every mandatory criterion is met and none has a
            weight, so there is nothing to rank by).
        total: The weighted mean of the scores, on the scale; `None` while a score with a weight is missing.
        rank: The place among the ranked items; `None` in every other state.
        missing: The criteria that need a value and have none, in the criteria's order.
        failed: The mandatory criteria the item does not meet, in the criteria's order.
    """

    key: str
    state: ItemState
    total: Decimal | None
    rank: int | None
    missing: tuple[str, ...]
    failed: tuple[str, ...]


@dataclass(frozen=True)
class ScoreSummary:
    """The evaluators' scores of one cell.

    Attributes:
        lowest / highest: The range.
        mean: Their arithmetic mean, to the places a score is stored with.
        spread: `highest - lowest`.
        marked: Whether the spread reaches the threshold, so the difference should be discussed.
    """

    lowest: Decimal
    highest: Decimal
    mean: Decimal
    spread: Decimal
    marked: bool


def weight_shares(weights: Mapping[str, Decimal]) -> dict[str, Decimal]:
    """Weights as percentages of their total.

    Args:
        weights: A non-negative weight for each criterion.

    Returns:
        The share of each, unrounded; empty for no criteria.

    Raises:
        AssessmentError: A weight is negative, or all of them are zero.
    """
    if not weights:
        return {}
    if any(weight < 0 for weight in weights.values()):
        raise AssessmentError("A weight cannot be negative.")
    total = sum(weights.values(), Decimal(0))
    if total == 0:
        raise AssessmentError("At least one weighted criterion needs a weight above zero.")
    return {key: weight * 100 / total for key, weight in weights.items()}


def rank_order_weights(ranks: Mapping[str, int]) -> dict[str, Decimal]:
    """Weights from an order of importance (rank-order centroid): of `n` criteria the one in place `i` gets
    `(1/n) * sum(1/k for k = i..n)`.

    Args:
        ranks: The place of each criterion, 1 being the most important. Criteria with the same number are tied and share
            the mean of the places they take up; only the order of the numbers matters, so gaps are allowed.

    Returns:
        The weights, which total 1.
    """
    count = len(ranks)
    ordered = sorted(ranks, key=lambda key: ranks[key])
    centroid: list[Decimal] = [Decimal(0)] * count
    tail = Decimal(0)
    for place in range(count, 0, -1):
        tail += Decimal(1) / place
        centroid[place - 1] = tail / count
    weights: dict[str, Decimal] = {}
    start = 0
    while start < count:
        end = start
        while end < count and ranks[ordered[end]] == ranks[ordered[start]]:
            end += 1
        shared = sum(centroid[start:end], Decimal(0)) / (end - start)
        weights.update({key: shared for key in ordered[start:end]})
        start = end
    return weights


def criterion_problem(
    criterion_type: CriterionType, *, score_method: ScoreMethod, is_mandatory: bool, minimum: Decimal | None, is_weighted: bool,
    given_by_evaluators: bool, unit: str | None, scale_min: int, scale_max: int,
) -> str | None:
    """Why a criterion may not have these settings together, or `None`.

    Args:
        criterion_type: Its type.
        score_method: How its scores are found.
        is_mandatory: Whether an item has to meet it.
        minimum: The lowest score that meets it.
        is_weighted: Whether it adds to the total.
        given_by_evaluators: Whether each evaluator gives its value.
        unit: Its unit.
        scale_min / scale_max: The assessment's scale.

    Returns:
        A sentence for the person.
    """
    judged = criterion_type in JUDGED_TYPES
    if score_method is ScoreMethod.PAIRWISE and criterion_type is not CriterionType.SCALE:
        return "Options can be compared in pairs only under a Scale criterion."
    if is_weighted and not judged:
        return "A Text or Number criterion is for information, so it cannot have a weight."
    if given_by_evaluators and judged:
        return "Who gives the value can be chosen only for a Text or Number criterion."
    if unit is not None and criterion_type is not CriterionType.NUMBER:
        return "Only a Number criterion has a unit."
    if criterion_type is CriterionType.SCALE and is_mandatory:
        if minimum is None:
            return "A mandatory Scale criterion needs the minimum score that an option has to reach."
        if not scale_min <= minimum <= scale_max:
            return f"The minimum score must be from {scale_min} to {scale_max}."
    elif minimum is not None:
        return "Only a mandatory Scale criterion has a minimum score."
    return None


def requires_value(criterion: CriterionInput) -> bool:
    """Whether the result needs a value under the criterion."""
    return criterion.is_mandatory or criterion.weight is not None


def counted_score(criterion: CriterionInput, cell: CellInput, *, scale_min: int, scale_max: int) -> Decimal | None:
    """What a cell adds to a total before its weight: the score, or the highest one for a pass and the lowest for a fail.

    Returns:
        `None` for no value.
    """
    if criterion.type is CriterionType.PASS_FAIL:
        counted = {AssessmentResult.PASS: Decimal(scale_max), AssessmentResult.FAIL: Decimal(scale_min)}
        return None if cell.result is None else counted.get(cell.result)
    return cell.score


def _is_given(criterion: CriterionInput, cell: CellInput) -> bool:
    """Whether the cell holds a value of the criterion's type. "Not assessed" is none."""
    if criterion.type is CriterionType.SCALE:
        return cell.score is not None
    if criterion.type is CriterionType.PASS_FAIL:
        return cell.result not in (None, AssessmentResult.NOT_ASSESSED)
    return cell.has_text if criterion.type is CriterionType.TEXT else cell.number is not None


def _is_failed(criterion: CriterionInput, cell: CellInput) -> bool:
    """Whether the cell rules its item out."""
    if not criterion.is_mandatory:
        return False
    if criterion.type is CriterionType.SCALE:
        return cell.score is not None and criterion.minimum is not None and stored_score(cell.score) < criterion.minimum
    return cell.result is AssessmentResult.FAIL


def has_value(table: Any) -> ColumnElement[bool]:
    """Whether a row of a table with `AssessmentScoreMixin` holds a value, as the condition of a query. "Not assessed" is one."""
    return func.num_nonnulls(table.score, table.result, table.text_value, table.number_value) > 0


def rank_items(
    items: Sequence[str], criteria: Sequence[CriterionInput], cells: Mapping[tuple[str, str], CellInput],
    *, scale_min: int, scale_max: int,
) -> list[ItemResult]:
    """Totals, states and ranks of the items.

    Args:
        items: The items.
        criteria: The criteria, in display order.
        cells: The value of each `(item, criterion)`; an absent key is a missing value.
        scale_min / scale_max: The ends of the scale.

    Returns:
        One result per item, in the order of `items`.

    Raises:
        AssessmentError: The weights cannot be used (`weight_shares`).
    """
    weighted = {c.key: c.weight for c in criteria if c.weight is not None}
    counting = [c for c in criteria if c.weight is not None]
    needed = [c for c in criteria if requires_value(c)]
    shares = weight_shares(weighted)
    model = ScoringModelDefinition(
        key="assessment", label="Assessment", axis_keys=tuple(weighted), combination="weighted_sum",
        importance=tuple((key, float(share)) for key, share in shares.items()),
    )
    top = {key: Decimal(scale_max) for key in weighted}
    lowest = {key: Decimal(0) for key in weighted}

    results: list[ItemResult] = []
    for item in items:
        values = {c.key: cells.get((item, c.key), CellInput()) for c in criteria}
        failed = tuple(c.key for c in needed if _is_failed(c, values[c.key]))
        missing = tuple(c.key for c in needed if not _is_given(c, values[c.key]))
        total: Decimal | None = None
        if weighted:
            scores = {c.key: counted_score(c, values[c.key], scale_min=scale_min, scale_max=scale_max) for c in counting}
            scored = compute_score(model, scores, top, [], min_weights=lowest)
            if scored is not None:
                total = (scored.raw * scale_max / 100).quantize(_TOTAL_PLACES)
        state: ItemState = "ruled_out" if failed else "incomplete" if missing or not needed else "ranked" if weighted else "passed"
        results.append(ItemResult(item, state, total, None, missing, failed))

    places: dict[Decimal, int] = {}
    for place, total in enumerate(sorted((r.total for r in results if r.state == "ranked" and r.total is not None), reverse=True), 1):
        places.setdefault(total, place)
    return [
        ItemResult(r.key, r.state, r.total, places[r.total], r.missing, r.failed)
        if r.state == "ranked" and r.total is not None else r
        for r in results
    ]


def pairwise_scores(weights: Mapping[str, float], *, scale_max: int) -> dict[str, Decimal]:
    """Scores on the scale from the weights of a pairwise comparison (`services.pairwise.evaluate`): each weight divided by
    the best one's, so the best item gets the full score and the rest keep their proportions to it.

    Args:
        weights: The weight of each item; empty while the judgements do not connect every item.
        scale_max: The highest score of the scale.
    """
    best = max(weights.values(), default=0.0)
    if best <= 0:
        return {}
    return {key: (Decimal(str(weight / best)) * scale_max).quantize(_TOTAL_PLACES) for key, weight in weights.items()}


def summarise(scores: Sequence[Decimal], *, threshold: Decimal) -> ScoreSummary | None:
    """The range, mean and spread of the evaluators' scores of one cell.

    Args:
        scores: The scores of the evaluators who have not been withdrawn.
        threshold: The spread, in points, from which the cell is marked.

    Returns:
        `None` when nobody has scored it.
    """
    if not scores:
        return None
    return score_summary(min(scores), max(scores), sum(scores, Decimal(0)) / len(scores), threshold=threshold)


def score_summary(lowest: Decimal, highest: Decimal, mean: Decimal, *, threshold: Decimal) -> ScoreSummary:
    """`summarise` for a cell whose range and mean the database has calculated."""
    spread = highest - lowest
    # A threshold of zero would mark cells on which everyone agrees.
    return ScoreSummary(lowest, highest, stored_score(mean), spread, spread > 0 and spread >= threshold)


def stored_score(value: Decimal) -> Decimal:
    """A calculated score rounded as a score is stored, so it compares equal to one entered. Halves go up, as the database and the
    browser round them."""
    return value.quantize(_SCORE_PLACES, ROUND_HALF_UP)


def unanimous_result(results: Collection[AssessmentResult]) -> AssessmentResult | None:
    """The result every evaluator gave a Pass or Fail criterion, or `None` when they differ, nobody answered or it was not
    assessed. A result is offered only in that case, because a mean of pass and fail has no meaning."""
    found = set(results)
    only = found.pop() if len(found) == 1 else None
    return None if only is AssessmentResult.NOT_ASSESSED else only


def scores_sealed(mode: ScoringMode, opened_at: datetime | None) -> bool:
    """Whether evaluators' scores are withheld: they score independently and the scores have not been opened."""
    return mode is ScoringMode.INDEPENDENT and opened_at is None


def readable_scores(
    evaluator_column: Any, *, sealed: bool, own_evaluator_ids: Collection[UUID], reads_others: bool,
    entered_once: ColumnElement[bool] | None = None,
) -> ColumnElement[bool]:
    """The condition every read of scores or option judgements applies.

    While the scores are sealed a reader gets only those of the evaluators they are or act for. Everyone else, the owner,
    the moderator and administrators included, gets none, and nobody gets an agreed score, because it could be read as the
    result the evaluators should reach. Once they are open everyone reads the agreed scores, and an individual evaluator's only
    where `reads_others` says so.

    Args:
        evaluator_column: The table's evaluator column; null marks an agreed score.
        sealed: `scores_sealed` for the assessment.
        own_evaluator_ids: The evaluator rows of the assessment that the reader is, or is an effective member of; empty
            for a report, a bundle or any other reader that is nobody's evaluator.
        reads_others: Whether individual evaluators' scores may be read once they are open: the reader has that right, or
            only their mean and range are taken from them. It has no effect while the scores are sealed.
        entered_once: The condition of values that no evaluator gives: facts under a Text or Number criterion that is entered
            once. Everyone reads them in every state, because they disclose nothing an evaluator judged.

    Returns:
        A SQL condition for the query's `where`.
    """
    own = evaluator_column.in_(list(own_evaluator_ids))
    if sealed:
        return own if entered_once is None else or_(own, entered_once)
    return true() if reads_others else or_(evaluator_column.is_(None), own)


def is_provisional(basis: ValueBasis, confirmed_at: datetime | None) -> bool:
    """Whether a value is an AI client's own proposal that no person has confirmed."""
    return basis is ValueBasis.PROPOSED and confirmed_at is None


def unconfirmed(table: Any) -> ColumnElement[bool]:
    """`is_provisional` as the condition of a query over a table with `ValueBasisMixin`."""
    return and_(table.basis == ValueBasis.PROPOSED, table.confirmed_at.is_(None))


def proposal_refusal(*, rationale: str | None, holds_judgement: bool) -> str | None:
    """Why an AI client's own view may not be recorded, or `None` when it may.

    Args:
        rationale: The rationale the value would have.
        holds_judgement: Whether a person's judgement is there already: one they entered, answered or confirmed.

    Returns:
        A clause that completes a sentence naming the value.
    """
    if holds_judgement:
        return "it holds a person's judgement. Ask the person, and record their answer with the basis `answered`"
    if rationale is None or not rationale.strip():
        return "a proposal needs a rationale. If a person gave this answer, record it with the basis `answered`"
    return None


def basis_of(stated: ValueBasis | None, *, via_ai_client: bool) -> ValueBasis:
    """The basis to store for a value.

    Args:
        stated: What the request said.
        via_ai_client: Whether the request came through the MCP server.

    Returns:
        `ENTERED` for a request from the application, whatever it states. For an AI client the stated basis, and
        `PROPOSED` when it states none or claims that a person entered the value.
    """
    if not via_ai_client:
        return ValueBasis.ENTERED
    return ValueBasis.ANSWERED if stated is ValueBasis.ANSWERED else ValueBasis.PROPOSED
