"""
Module: modules.decisions.comparisons.matrix

The scores of a comparison and the result calculated from them. Nothing here is stored: totals, ranks and sensitivity are
calculated from the scores, weights and judgements on every read.

Responsibilities:
- `load`: the whole matrix without its text, with each option's total, state and rank.
- `weights_of`: the criteria weights as shares, or why they give no result yet.
- `judged_scores`, `judged`: what a set of pairwise judgements says.
- `CellSummary`: what the evaluators' values of one cell come to, and the value they offer.
- `sensitivities`: how far each weight can move before the first-ranked option, or the recommended set, changes.

Design decisions:
- The number of statements depends on how the comparison is scored, never on how many options or criteria it has.
- While evaluators' scores are withheld nothing is calculated, because a total or a missing cell would disclose them.
- Once independent scores are open, a cell uses its agreed value, else the mean of its evaluators' scores or the mandatory result
  they all gave. A withdrawn evaluator counts in neither. Until every cell is agreed the result is provisional.
- The database calculates the range and mean of a cell, because a matrix has one score per cell and evaluator.
- A value an AI client proposed counts where scores are entered directly, and makes the result provisional. Where evaluators score,
  neither an evaluator's proposal nor a proposed agreed score counts until a person confirms it, because there is already a
  person's view to use.
- A score agreed for a criterion scored in pairs stands before the one its agreed answers give.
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
from typing import Any, Literal

from sqlalchemy import String, cast, exists, func, not_, or_, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.assessment import CriterionKind, MandatoryResult, ScoreMethod, ScoringMode, WeightingMethod
from app.modules.decisions.comparisons.models import (
    ComparisonCriterion,
    ComparisonEvaluator,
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
    ScoreSummary,
    is_provisional,
    pairwise_scores,
    rank_items,
    readable_scores,
    score_summary,
    scores_sealed,
    stored_score,
    summarise,
    unanimous_result,
    unconfirmed,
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
        proposed: How many of the values they come from an AI client proposed and nobody has confirmed.
    """

    shares: dict[str, float]
    problem: str | None = None
    unconnected: list[str] = field(default_factory=list)
    proposed: int = 0


def importance_counts(comparison: OptionsComparison, criterion: ComparisonCriterion) -> bool:
    """Whether the result uses the importance stored on the criterion: that it is mandatory, or a weight that does not come from
    pairwise answers."""
    return criterion.kind is CriterionKind.MANDATORY or comparison.weighting_method is not WeightingMethod.PAIRWISE


def importance_is_proposed(comparison: OptionsComparison, criterion: ComparisonCriterion) -> bool:
    """Whether the result uses an importance that an AI client proposed and nobody has confirmed."""
    return importance_counts(comparison, criterion) and is_provisional(criterion.basis, criterion.confirmed_at)


def weights_of(db: Session, comparison: OptionsComparison, criteria: Sequence[ComparisonCriterion]) -> Weights:
    """The shares of the weighted criteria.

    Args:
        db: Active session (read only).
        comparison: The comparison.
        criteria: Its criteria.
    """
    weighted = [c for c in criteria if c.kind is CriterionKind.WEIGHTED]
    proposed = sum(importance_is_proposed(comparison, c) for c in criteria)
    if comparison.weighting_method is WeightingMethod.PAIRWISE and weighted:
        keys = [str(c.id) for c in weighted]
        answers = weight_judgements(db, [c.id for c in weighted])
        proposed += answers.proposed
        result = judged(keys, answers.judgements)
        if result is None:
            return Weights({}, "There are more weighted criteria than one set of pairwise judgements may hold.", keys, proposed)
        if result.weights is None:
            return Weights({}, "The judgements do not connect every weighted criterion yet.", result.missing, proposed)
    try:
        shares = weight_shares({str(c.id): c.weight for c in weighted})
    except AssessmentError as exc:
        return Weights({}, str(exc), proposed=proposed)
    return Weights({key: float(share) for key, share in shares.items()}, proposed=proposed)


@dataclass
class Answers:
    """A set of pairwise answers.

    Attributes:
        judgements: The answers.
        proposed: How many of them an AI client proposed and nobody has confirmed.
    """

    judgements: list[Judgement] = field(default_factory=list)
    proposed: int = 0

    def add(self, preferred: uuid.UUID, other: uuid.UUID, strength: int, is_proposed: bool) -> None:
        """Adds one stored answer."""
        self.judgements.append(Judgement(str(preferred), str(other), strength))
        self.proposed += is_proposed


def weight_judgements(db: Session, criterion_ids: Collection[uuid.UUID], *, people_only: bool = False) -> Answers:
    """The stored answers between the given criteria.

    Args:
        db: Active session (read only).
        criterion_ids: The criteria.
        people_only: Leave out the proposals nobody has confirmed.
    """
    table = ComparisonWeightJudgement
    found = Answers()
    for row in db.execute(
        select(table.preferred_id, table.other_id, table.strength, unconfirmed(table)).where(
            table.preferred_id.in_(criterion_ids), table.other_id.in_(criterion_ids),
            *([not_(unconfirmed(table))] if people_only else []),
        ).order_by(table.id)
    ).tuples():
        found.add(*row)
    return found


#: Where independent scoring stands: evaluators are scoring, the open scores are being agreed, or every cell is agreed.
Stage = Literal["scoring", "moderation", "agreed"]
Cell = tuple[str, str]


@dataclass(frozen=True)
class CellSummary:
    """The values the evaluators gave one cell, those withdrawn left out.

    Attributes:
        scores: The range, mean and spread, for a weighted criterion.
        results: How many gave each result, for a mandatory one.
    """

    scores: ScoreSummary | None = None
    results: dict[MandatoryResult, int] = field(default_factory=dict)

    @property
    def marked(self) -> bool:
        """Whether the evaluators differ enough that the cell should be discussed."""
        return self.scores.marked if self.scores is not None else len(self.results) > 1

    @property
    def offer(self) -> CellInput | None:
        """The value used until one is agreed: the mean, or the mandatory result every evaluator gave."""
        if self.scores is not None:
            return CellInput(self.scores.mean)
        result = unanimous_result(self.results)
        return None if result is None else CellInput(result=result)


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
        agreed: The cells whose value is agreed.
        summaries: The evaluators' values of each cell, once independent scores are open.
        stage: `Stage`, or `None` while one score per cell is entered directly.
        proposed_cells: The cells whose value is, or rests on, a proposal nobody has confirmed.
        proposed_values: How many unconfirmed proposals the result rests on: scores, answers, weights, and that a criterion
            is mandatory.
        weights: `Weights`.
        unconnected: By criterion scored in pairs, the options its answers do not reach.
        results: One per option, by id.
    """

    options: list[OptionRow]
    criteria: list[ComparisonCriterion]
    withheld: bool
    cells: dict[Cell, CellInput]
    weights: Weights
    unconnected: dict[str, list[str]]
    results: dict[str, ItemResult]
    agreed: frozenset[Cell] = frozenset()
    summaries: dict[Cell, CellSummary] = field(default_factory=dict)
    stage: Stage | None = None
    proposed_cells: frozenset[Cell] = frozenset()
    proposed_values: int = 0

    @property
    def unagreed(self) -> int:
        """How many cells of an open independent scoring have no agreed value."""
        return len(self.options) * len(self.criteria) - len(self.agreed) if self.stage in ("moderation", "agreed") else 0

    @property
    def is_provisional(self) -> bool:
        """Whether the result rests on a value nobody has agreed or confirmed."""
        return self.stage == "moderation" or self.proposed_values > 0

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


def has_options(db: Session, comparison_id: uuid.UUID) -> bool:
    """Whether the comparison has an option."""
    return bool(db.scalar(select(exists().where(ComparisonOption.comparison_id == comparison_id))))


def has_agreed_values(db: Session, comparison_id: uuid.UUID) -> bool:
    """Whether an agreed score or answer about options exists. It says nothing about evaluators' scores, so it may be asked
    while they are sealed."""
    ids = select(ComparisonCriterion.id).where(ComparisonCriterion.comparison_id == comparison_id)
    return bool(db.scalar(select(or_(
        exists().where(
            ComparisonScore.criterion_id.in_(ids), ComparisonScore.evaluator_id.is_(None),
            or_(ComparisonScore.score.is_not(None), ComparisonScore.result.is_not(None)),
        ),
        exists().where(ComparisonOptionJudgement.criterion_id.in_(ids), ComparisonOptionJudgement.evaluator_id.is_(None)),
    ))))


def is_withheld(comparison: OptionsComparison) -> bool:
    """Whether the evaluators' scores, and every result, are withheld."""
    return scores_sealed(comparison.scoring_mode, comparison.scoring_opened_at)


def agreed(table: Any, comparison: OptionsComparison) -> tuple[Any, Any]:
    """The conditions every read of agreed scores or option judgements applies: the agreed set only, and nothing while the
    scores are sealed."""
    return table.evaluator_id.is_(None), readable_scores(
        table.evaluator_id, sealed=is_withheld(comparison), own_evaluator_ids=(), reads_others=False,
    )


def counted(table: Any, comparison: OptionsComparison) -> tuple[Any, ...]:
    """The conditions of the agreed values the result uses. Where evaluators score, a proposed agreed value is not agreed."""
    people_only = [not_(unconfirmed(table))] if comparison.scoring_mode is ScoringMode.INDEPENDENT else []
    return *agreed(table, comparison), *people_only


def counted_evaluators(comparison: OptionsComparison) -> Any:
    """The evaluators of the comparison whose values count: those not withdrawn, as a subquery of their ids."""
    return select(ComparisonEvaluator.id).where(
        ComparisonEvaluator.comparison_id == comparison.id, ComparisonEvaluator.withdrawn_at.is_(None),
    )


def option_judgements(db: Session, comparison: OptionsComparison, criterion_ids: Collection[uuid.UUID]) -> dict[str, Answers]:
    """The agreed answers about options that the result uses, by criterion."""
    found = _judgements(db, criterion_ids, *counted(ComparisonOptionJudgement, comparison))
    return {criterion_id: answers for (_, criterion_id), answers in found.items()}


def _judgements(db: Session, criterion_ids: Collection[uuid.UUID], *conditions: Any) -> dict[tuple[str | None, str], Answers]:
    """The answers about options that meet `conditions`, by evaluator (`None` for the agreed set) and criterion."""
    found: dict[tuple[str | None, str], Answers] = {}
    if criterion_ids:
        table = ComparisonOptionJudgement
        for evaluator_id, criterion_id, *answer in db.execute(
            select(table.evaluator_id, table.criterion_id, table.preferred_id, table.other_id, table.strength, unconfirmed(table))
            .where(table.criterion_id.in_(criterion_ids), *conditions).order_by(table.id)
        ):
            key = (None if evaluator_id is None else str(evaluator_id), str(criterion_id))
            found.setdefault(key, Answers()).add(*answer)
    return found


def _open_to_calculation(table: Any, comparison: OptionsComparison) -> tuple[Any, ...]:
    """The conditions of the evaluators' values a mean and a range are calculated from."""
    return table.evaluator_id.in_(counted_evaluators(comparison)), not_(unconfirmed(table)), readable_scores(
        table.evaluator_id, sealed=is_withheld(comparison), own_evaluator_ids=(), reads_others=True,
    )


def summaries(
    db: Session, comparison: OptionsComparison, options: Sequence[str], in_pairs: Collection[uuid.UUID],
    *, cells: tuple[Collection[uuid.UUID], Collection[uuid.UUID]] | None = None,
) -> dict[Cell, CellSummary]:
    """What the evaluators' values of each cell come to. An evaluator's answers in pairs score the options they connect.

    Args:
        db: Active session (read only).
        comparison: A comparison whose scores are open; a sealed one has no summaries.
        options: Every option, in order.
        in_pairs: The criteria scored in pairs to summarise.
        cells: `(options, criteria)` to read scores of; every cell when `None`.
    """
    table, threshold = ComparisonScore, comparison.spread_threshold
    kinds = (MandatoryResult.PASS, MandatoryResult.FAIL, MandatoryResult.NOT_ASSESSED)
    found: dict[Cell, CellSummary] = {}
    for option_id, criterion_id, lowest, highest, mean, *counts in db.execute(
        # query-order-ok: a map
        select(
            cast(table.option_id, String), cast(table.criterion_id, String), func.min(table.score), func.max(table.score),
            func.avg(table.score), *(func.count().filter(table.result == kind) for kind in kinds),
        )
        .where(
            *_open_to_calculation(table, comparison), or_(table.score.is_not(None), table.result.is_not(None)),
            *([] if cells is None else [table.option_id.in_(cells[0]), table.criterion_id.in_(cells[1])]),
        )
        .group_by(table.option_id, table.criterion_id)
    ):
        found[(option_id, criterion_id)] = (
            CellSummary(score_summary(lowest, highest, mean, threshold=threshold)) if mean is not None
            else CellSummary(results={kind: count for kind, count in zip(kinds, counts, strict=True) if count})
        )
    derived: dict[Cell, list[Decimal]] = {}
    answers = _judgements(db, in_pairs, *_open_to_calculation(ComparisonOptionJudgement, comparison))
    for (_, criterion_id), given in answers.items():
        for option_id, score in judged_scores(options, given.judgements, comparison.scale_max)[0].items():
            derived.setdefault((option_id, criterion_id), []).append(stored_score(score))
    for cell, scores in derived.items():
        found[cell] = CellSummary(summarise(scores, threshold=threshold))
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
        return Matrix(options, criteria, True, {}, weights, {}, {}, stage="scoring", proposed_values=weights.proposed)

    in_pairs = [c.id for c in criteria if scored_in_pairs(c)]
    # Identifiers are read as text: a large matrix has tens of thousands of cells, and building a UUID for each costs more
    # than reading them.
    cells: dict[Cell, CellInput] = {}
    proposed: set[Cell] = set()
    for option_id, key, score, result, is_proposed in db.execute(
        # query-order-ok: a map
        select(
            cast(ComparisonScore.option_id, String), cast(ComparisonScore.criterion_id, String),
            ComparisonScore.score, ComparisonScore.result, unconfirmed(ComparisonScore),
        )
        .join(ComparisonCriterion, ComparisonCriterion.id == ComparisonScore.criterion_id)
        .where(
            ComparisonCriterion.comparison_id == comparison.id,
            or_(ComparisonScore.score.is_not(None), ComparisonScore.result.is_not(None)), *counted(ComparisonScore, comparison),
        )
    ):
        cells[option_id, key] = CellInput(score, result)
        if is_proposed:
            proposed.add((option_id, key))
    proposed_values = weights.proposed + len(proposed)
    keys = [str(option.id) for option in options]
    answers = option_judgements(db, comparison, in_pairs)
    for criterion_id in in_pairs:
        given = answers.get(str(criterion_id), Answers())
        proposed_values += given.proposed
        for key, score in judged_scores(keys, given.judgements, comparison.scale_max)[0].items():
            cell = (key, str(criterion_id))
            if cell not in cells:
                cells[cell] = CellInput(score)
                if given.proposed:
                    proposed.add(cell)
    settled: frozenset[Cell] = frozenset()
    evaluated: dict[Cell, CellSummary] = {}
    stage: Stage | None = None
    if comparison.scoring_mode is ScoringMode.INDEPENDENT:
        settled = frozenset(cells)
        evaluated = summaries(db, comparison, keys, in_pairs)
        for cell, summary in evaluated.items():
            if cell not in cells and summary.offer is not None:
                cells[cell] = summary.offer
        stage = "agreed" if len(settled) == len(options) * len(criteria) else "moderation"
    unconnected = {
        str(criterion_id): apart for criterion_id in in_pairs
        if (apart := [key for key in keys if (key, str(criterion_id)) not in cells])
    }
    return Matrix(
        options, criteria, False, cells, weights, unconnected, _results(comparison, keys, criteria, cells, weights),
        settled, evaluated, stage, frozenset(proposed), proposed_values,
    )


def scored_in_pairs(criterion: ComparisonCriterion) -> bool:
    """Whether the options are compared in pairs under the criterion."""
    return criterion.kind is CriterionKind.WEIGHTED and criterion.score_method is ScoreMethod.PAIRWISE


def _results(
    comparison: OptionsComparison, keys: list[str], criteria: Sequence[ComparisonCriterion],
    cells: dict[Cell, CellInput], weights: Weights,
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
