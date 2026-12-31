"""
Module: modules.decisions.comparisons.matrix

The scores of a comparison and the result calculated from them. Nothing here is stored: totals, ranks and sensitivity are
calculated from the scores, weights and judgements on every read.

Responsibilities:
- `load`: the whole matrix without its text, with each option's total, state and rank.
- `weights_of`: the criteria weights as shares, or why they give no result yet.
- `judged_scores`, `judged`: what a set of pairwise judgements says.
- `sensitivities`: how far each weight can move before the first-ranked option, or the recommended set, changes.

Design decisions:
- The number of statements depends on how the comparison is scored, never on how many options or criteria it has.
- While evaluators' scores are withheld nothing is calculated, because a total or a missing cell would disclose them.
- Judgements that do not reach every option score those they do connect, against the best of them. An option just added is
  then incomplete, as it is under a criterion with no score for it, and the others keep their results.
- Weights judged in pairs give no total until they connect every weighted criterion, since the missing weight belongs in
  every total. A failed mandatory criterion rules an option out all the same.
- The pairwise calculation grows with the cube of the number of items, so its result is kept in memory for the same
  judgements. The key holds identifiers and strengths only.

Dependencies: `services.assessment`, `services.pairwise`, `services.sensitivity`.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from functools import lru_cache
from typing import Any

from sqlalchemy import String, cast, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.assessment import CriterionKind, ScoreMethod, WeightingMethod
from app.modules.decisions.comparisons.models import (
    ComparisonCriterion,
    ComparisonOption,
    ComparisonOptionJudgement,
    ComparisonScore,
    ComparisonWeightJudgement,
    OptionsComparison,
)
from app.services.assessment import (
    AssessmentError,
    CellInput,
    CriterionInput,
    ItemResult,
    pairwise_scores,
    rank_items,
    readable_scores,
    scores_sealed,
    weight_shares,
)
from app.services.pairwise import Judgement, PairwiseError, PairwiseResult, evaluate
from app.services.sensitivity import CriterionSensitivity, sensitivity


@lru_cache(maxsize=256)
def _evaluated(items: tuple[str, ...], judgements: tuple[Judgement, ...], max_items: int) -> PairwiseResult:
    """`pairwise.evaluate`, kept for the same items and answers. The result is shared, so a caller never changes it."""
    return evaluate(items, judgements, max_items=max_items)


def judged(items: Sequence[str], judgements: Iterable[Judgement]) -> PairwiseResult | None:
    """What pairwise answers say about `items`; answers about other items are ignored.

    Returns:
        The result, or `None` for no items or more than the server allows in one set.
    """
    held = set(items)
    answers = tuple(sorted(
        (j for j in judgements if j.preferred in held and j.other in held), key=lambda j: (j.preferred, j.other),
    ))
    try:
        return _evaluated(tuple(items), answers, get_settings().pairwise_max_items) if items else None
    except PairwiseError:
        return None


def judged_scores(items: Sequence[str], judgements: Sequence[Judgement], scale_max: int) -> tuple[dict[str, Decimal], list[str]]:
    """The options' scores under a criterion scored in pairs.

    Args:
        items: The options, in order.
        judgements: The answers.
        scale_max: The highest score.

    Returns:
        `(score by option, options the answers do not connect)`.
    """
    result = judged(items, judgements)
    if result is None:
        return {}, list(items)
    if result.weights is None:
        apart = set(result.missing)
        connected = [item for item in items if item not in apart]
        if len(connected) < 2:
            return {}, list(items)
        result = judged(connected, judgements)
        if result is None or result.weights is None:
            return {}, list(items)
        return pairwise_scores(result.weights, scale_max=scale_max), [item for item in items if item in apart]
    return pairwise_scores(result.weights, scale_max=scale_max), []


@dataclass(frozen=True)
class Weights:
    """The criteria weights as a result uses them.

    Attributes:
        shares: Each weighted criterion's percentage of the total.
        problem: Why they give no result yet, in words for a person; `None` when they do.
        unconnected: The weighted criteria the pairwise answers do not reach.
    """

    shares: dict[str, float]
    problem: str | None = None
    unconnected: list[str] = field(default_factory=list)


def weights_of(db: Session, comparison: OptionsComparison, criteria: Sequence[ComparisonCriterion]) -> Weights:
    """The shares of the weighted criteria.

    Args:
        db: Active session (read only).
        comparison: The comparison.
        criteria: Its criteria.
    """
    weighted = [c for c in criteria if c.kind is CriterionKind.WEIGHTED]
    if comparison.weighting_method is WeightingMethod.PAIRWISE and weighted:
        keys = [str(c.id) for c in weighted]
        result = judged(keys, weight_judgements(db, [c.id for c in weighted]))
        if result is None:
            return Weights({}, "There are more weighted criteria than one set of pairwise judgements may hold.", keys)
        if result.weights is None:
            return Weights({}, "The judgements do not connect every weighted criterion yet.", result.missing)
    try:
        shares = weight_shares({str(c.id): c.weight for c in weighted})
    except AssessmentError as exc:
        return Weights({}, str(exc))
    return Weights({key: float(share) for key, share in shares.items()})


def weight_judgements(db: Session, criterion_ids: Collection[uuid.UUID]) -> list[Judgement]:
    """The stored answers between the given criteria."""
    table = ComparisonWeightJudgement
    return [
        Judgement(str(preferred), str(other), strength) for preferred, other, strength in db.execute(
            select(table.preferred_id, table.other_id, table.strength)
            .where(table.preferred_id.in_(criterion_ids), table.other_id.in_(criterion_ids)).order_by(table.id)
        )
    ]


@dataclass(frozen=True)
class OptionRow:
    """An option without its text."""

    id: uuid.UUID
    label: str
    position: int
    is_recommended: bool


@dataclass(frozen=True)
class Matrix:
    """A comparison's options, criteria, scores and result.

    Attributes:
        options / criteria: In display order.
        withheld: Whether the scores are sealed, in which case `cells` and `results` are empty.
        cells: The agreed or calculated value of each `(option, criterion)` that has one.
        weights: `Weights`.
        unconnected: By criterion scored in pairs, the options its answers do not reach.
        results: One per option, by id.
    """

    options: list[OptionRow]
    criteria: list[ComparisonCriterion]
    withheld: bool
    cells: dict[tuple[str, str], CellInput]
    weights: Weights
    unconnected: dict[str, list[str]]
    results: dict[str, ItemResult]

    def ranked_order(self) -> list[OptionRow]:
        """The options as a result lists them: ranked ones by rank, then those that passed, are incomplete or ruled out."""
        places = {"ranked": 0, "passed": 1, "incomplete": 2, "ruled_out": 3}

        def place(option: OptionRow) -> tuple[int, int, int, str]:
            result = self.results.get(str(option.id))
            state, rank = (result.state, result.rank or 0) if result else ("incomplete", 0)
            return places[state], rank, option.position, str(option.id)

        return sorted(self.options, key=place)


def criteria_of(db: Session, comparison_id: uuid.UUID) -> list[ComparisonCriterion]:
    """The comparison's criteria in display order."""
    return list(db.scalars(
        select(ComparisonCriterion).where(ComparisonCriterion.comparison_id == comparison_id)
        .order_by(ComparisonCriterion.position, ComparisonCriterion.id)
    ))


def is_withheld(comparison: OptionsComparison) -> bool:
    """Whether the evaluators' scores, and every result, are withheld."""
    return scores_sealed(comparison.scoring_mode, comparison.scoring_opened_at)


def agreed(table: Any, comparison: OptionsComparison) -> tuple[Any, Any]:
    """The conditions every read of agreed scores or option judgements applies: the agreed set only, and nothing while the
    scores are sealed."""
    return table.evaluator_id.is_(None), readable_scores(
        table.evaluator_id, sealed=is_withheld(comparison), own_evaluator_ids=(),
    )


def option_judgements(db: Session, comparison: OptionsComparison, criterion_ids: Collection[uuid.UUID]) -> dict[str, list[Judgement]]:
    """The agreed answers about options, by criterion."""
    found: dict[str, list[Judgement]] = {}
    if criterion_ids:
        table = ComparisonOptionJudgement
        for criterion_id, preferred, other, strength in db.execute(
            select(table.criterion_id, table.preferred_id, table.other_id, table.strength)
            .where(table.criterion_id.in_(criterion_ids), *agreed(table, comparison)).order_by(table.id)
        ):
            found.setdefault(str(criterion_id), []).append(Judgement(str(preferred), str(other), strength))
    return found


def load(db: Session, comparison: OptionsComparison) -> Matrix:
    """Reads the matrix and calculates its result.

    Args:
        db: Active session (read only).
        comparison: The comparison.
    """
    options = [
        OptionRow(*row) for row in db.execute(
            select(ComparisonOption.id, ComparisonOption.label, ComparisonOption.position, ComparisonOption.is_recommended)
            .where(ComparisonOption.comparison_id == comparison.id).order_by(ComparisonOption.position, ComparisonOption.id)
        )
    ]
    criteria = criteria_of(db, comparison.id)
    weights = weights_of(db, comparison, criteria)
    if is_withheld(comparison):
        return Matrix(options, criteria, True, {}, weights, {}, {})

    in_pairs = [c.id for c in criteria if scored_in_pairs(c)]
    # Identifiers are read as text: a large matrix has tens of thousands of cells, and building a UUID for each costs more
    # than reading them.
    cells = {
        (option_id, criterion_id): CellInput(score, result) for option_id, criterion_id, score, result in db.execute(
            # query-order-ok: a map
            select(
                cast(ComparisonScore.option_id, String), cast(ComparisonScore.criterion_id, String),
                ComparisonScore.score, ComparisonScore.result,
            )
            .join(ComparisonCriterion, ComparisonCriterion.id == ComparisonScore.criterion_id)
            .where(
                ComparisonCriterion.comparison_id == comparison.id, ComparisonScore.criterion_id.not_in(in_pairs),
                *agreed(ComparisonScore, comparison),
            )
        )
    }
    keys = [str(option.id) for option in options]
    unconnected: dict[str, list[str]] = {}
    answers = option_judgements(db, comparison, in_pairs)
    for criterion_id in in_pairs:
        scores, apart = judged_scores(keys, answers.get(str(criterion_id), []), comparison.scale_max)
        cells.update({(key, str(criterion_id)): CellInput(score) for key, score in scores.items()})
        if apart:
            unconnected[str(criterion_id)] = apart
    return Matrix(options, criteria, False, cells, weights, unconnected, _results(comparison, keys, criteria, cells, weights))


def scored_in_pairs(criterion: ComparisonCriterion) -> bool:
    """Whether the options are compared in pairs under the criterion."""
    return criterion.kind is CriterionKind.WEIGHTED and criterion.score_method is ScoreMethod.PAIRWISE


def _results(
    comparison: OptionsComparison, keys: list[str], criteria: Sequence[ComparisonCriterion],
    cells: dict[tuple[str, str], CellInput], weights: Weights,
) -> dict[str, ItemResult]:
    """Each option's result; without usable weights an option has a state and no total."""
    inputs = [
        CriterionInput(str(c.id), c.kind, c.weight if weights.problem is None else Decimal(1)) for c in criteria
    ]
    results = rank_items(keys, inputs, cells, scale_max=comparison.scale_max)
    if weights.problem is not None:
        results = [
            replace(r, state="incomplete" if r.state == "ranked" else r.state, total=None, rank=None) for r in results
        ]
    return {r.key: r for r in results}


@dataclass(frozen=True)
class Sensitivities:
    """The sensitivity of the first-ranked option and of the recommended set; `None` where there is no lead to examine."""

    first_ranked: list[CriterionSensitivity] | None
    recommended: list[CriterionSensitivity] | None


def sensitivities(matrix: Matrix) -> Sensitivities:
    """How far each weight can move before the result changes."""
    ranked = [option for option in matrix.ranked_order() if (r := matrix.results.get(str(option.id))) and r.state == "ranked"]
    shares = matrix.weights.shares
    scores = {
        str(option.id): {key: float(matrix.cells[(str(option.id), key)].score or 0) for key in shares} for option in ranked
    }
    recommended = [str(option.id) for option in matrix.options if option.is_recommended]
    return Sensitivities(
        sensitivity(shares, scores, [str(ranked[0].id)]) if ranked else None, sensitivity(shares, scores, recommended),
    )
