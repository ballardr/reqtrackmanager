"""
Module: modules.decisions.comparisons.matrix

The scores of a comparison and the result calculated from them. Nothing here is stored: totals, ranks and sensitivity are
calculated from the scores, weights and judgements on every read.

Responsibilities:
- `load`: the whole matrix without its text, with each option's total, state and rank.
- `weights_of`: the criteria weights as shares, or why they give no result yet.
- `judged_scores`, `judged`: what a set of pairwise judgements says.
- `scale_of`, `own_scale`, `number_scoring_of`: the scale a criterion is scored on, and how its numbers become scores.
- `CellSummary`: what the evaluators' values of one cell come to, and the value they offer.
- `sensitivities`: how far each weight can move before the first-ranked option, or the recommended set, changes.

Design decisions:
- The number of statements depends on how the comparison is scored, never on how many options or criteria it has.
- While evaluators' scores are withheld nothing is calculated, because a total or a missing cell would disclose them.
- A text or number that is entered once is a fact and no evaluator's judgement: it is read while the scores are sealed, needs no
  agreement, and a proposed one counts as where scores are entered directly.
- Once independent scores are open, a cell uses its agreed value, else the mean of its evaluators' scores, or the result or number
  they all gave. Texts are never merged, so a text is missing until one is agreed. A withdrawn evaluator counts in
  neither. Until every cell is agreed the result is provisional.
- The difference between evaluators to discuss is stated for the default scale and applied to another scale in proportion.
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

from sqlalchemy import ColumnElement, String, and_, cast, exists, false, func, not_, or_, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.assessment import (
    JUDGED_TYPES,
    AssessmentResult,
    CriterionType,
    NumberScoringMethod,
    ScoreMethod,
    ScoringMode,
    WeightingMethod,
)
from app.modules.decisions.comparisons.models import (
    ComparisonCriterion,
    ComparisonEvaluator,
    ComparisonOption,
    ComparisonOptionJudgement,
    ComparisonScore,
    ComparisonWeightJudgement,
    OptionsComparison,
)
from app.schemas.assessment import NumberScoring
from app.services.assessment import (
    AssessmentError,
    CellInput,
    CriterionInput,
    ItemResult,
    Scale,
    ScoreSummary,
    counted_scores,
    difference_on,
    has_value,
    is_provisional,
    pairwise_scores,
    points,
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
        scale_max: The highest score of the criterion's scale.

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
        shares: The percentage of the total of each criterion with a weight.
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
    return criterion.is_mandatory or (criterion.is_weighted and comparison.weighting_method is not WeightingMethod.PAIRWISE)


def importance_is_proposed(comparison: OptionsComparison, criterion: ComparisonCriterion) -> bool:
    """Whether the result uses an importance that an AI client proposed and nobody has confirmed."""
    return importance_counts(comparison, criterion) and is_provisional(criterion.basis, criterion.confirmed_at)


def weights_of(db: Session, comparison: OptionsComparison, criteria: Sequence[ComparisonCriterion]) -> Weights:
    """The shares of the criteria that have a weight.

    Args:
        db: Active session (read only).
        comparison: The comparison.
        criteria: Its criteria.
    """
    weighted = [c for c in criteria if c.is_weighted]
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
        scores: The range, mean and spread, for a Scale criterion.
        results: How many gave each result, for a Pass or Fail one.
        number: The number they all gave, for a Number criterion; `None` when they differ.
        numbers_differ: Whether they gave different numbers.
        texts: How many gave a text, for a Text criterion.
    """

    scores: ScoreSummary | None = None
    results: dict[AssessmentResult, int] = field(default_factory=dict)
    number: Decimal | None = None
    numbers_differ: bool = False
    texts: int = 0

    @property
    def marked(self) -> bool:
        """Whether the evaluators differ enough that the cell should be discussed. Two texts always differ, which says nothing."""
        return self.scores.marked if self.scores is not None else len(self.results) > 1 or self.numbers_differ

    @property
    def offer(self) -> CellInput | None:
        """The value used until one is agreed: the mean, or the result or number every evaluator gave."""
        if self.scores is not None:
            return CellInput(self.scores.mean)
        if self.number is not None:
            return CellInput(number=self.number)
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
        withheld: Whether the scores are sealed, in which case `results` is empty and `cells` holds only values entered once.
        cells: The agreed or calculated value of each `(option, criterion)` that has one.
        agreed: The cells whose value is agreed.
        summaries: The evaluators' values of each cell, once independent scores are open.
        stage: `Stage`, or `None` while one score per cell is entered directly.
        unagreed: How many cells of an open independent scoring still need an agreed value.
        proposed_cells: The cells whose value is, or rests on, a proposal nobody has confirmed.
        proposed_values: How many unconfirmed proposals the result rests on: scores, answers, weights, and that a criterion
            is mandatory.
        weights: `Weights`.
        unconnected: By criterion scored in pairs, the options its answers do not reach.
        results: One per option, by id.
        points: What each value under a criterion with a weight scores, on the scale of its criterion.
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
    unagreed: int = 0
    proposed_cells: frozenset[Cell] = frozenset()
    proposed_values: int = 0
    points: dict[Cell, Decimal] = field(default_factory=dict)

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

    def ruled_out_extremes(self) -> dict[str, list[str]]:
        """By Number criterion scored by order: the ruled-out options that alone hold the best or the worst number."""
        found: dict[str, list[str]] = {}
        for criterion in self.criteria:
            scoring = number_scoring_of(criterion) if criterion.criterion_type is CriterionType.NUMBER and criterion.is_weighted else None
            if self.withheld or scoring is None or scoring.method is not NumberScoringMethod.ORDER:
                continue
            key = str(criterion.id)
            numbers = {item: cell.number for (item, other), cell in self.cells.items() if other == key and cell.number is not None}
            remaining = {number for item, number in numbers.items() if self.results[item].state != "ruled_out"}
            ends = {min(numbers.values()), max(numbers.values())} - remaining if numbers else set()
            held = [str(o.id) for o in self.options if numbers.get(str(o.id)) in ends]
            if held:
                found[key] = held
        return found


def criteria_of(db: Session, comparison_id: uuid.UUID) -> list[ComparisonCriterion]:
    """The comparison's criteria in display order."""
    return list(db.scalars(
        select(ComparisonCriterion).where(ComparisonCriterion.comparison_id == comparison_id)
        .order_by(ComparisonCriterion.position, ComparisonCriterion.id)
    ))


def has_options(db: Session, comparison_id: uuid.UUID) -> bool:
    """Whether the comparison has an option."""
    return bool(db.scalar(select(exists().where(ComparisonOption.comparison_id == comparison_id))))


def own_scale(criterion: Any) -> Scale | None:
    """The scale of its own of a criterion of a comparison or a template, or `None` while it follows the default one."""
    return None if criterion.scale_min is None or criterion.scale_max is None else (criterion.scale_min, criterion.scale_max)


def scale_of(comparison: OptionsComparison, criterion: ComparisonCriterion) -> Scale:
    """The scale the options are scored on under the criterion."""
    return own_scale(criterion) or (comparison.scale_min, comparison.scale_max)


def number_scoring_of(criterion: ComparisonCriterion) -> NumberScoring | None:
    """How a number under the criterion becomes a score; `None` where it does not."""
    return None if criterion.number_scoring is None else NumberScoring.model_validate(criterion.number_scoring)


def given_by_evaluators(criterion: ComparisonCriterion) -> bool:
    """Whether the evaluators of an independent scoring give the values under the criterion. A text or number is otherwise a fact
    that whoever edits the comparison enters once."""
    return criterion.criterion_type in JUDGED_TYPES or criterion.given_by_evaluators


def judged_criteria(comparison_id: uuid.UUID) -> Any:
    """The criteria whose values the evaluators of an independent scoring give (`given_by_evaluators`), as a subquery of ids."""
    return select(ComparisonCriterion.id).where(
        ComparisonCriterion.comparison_id == comparison_id,
        or_(ComparisonCriterion.criterion_type.in_(JUDGED_TYPES), ComparisonCriterion.given_by_evaluators.is_(True)),
    )


def entered_once(table: Any, comparison: OptionsComparison) -> ColumnElement[bool]:
    """The condition of the values that no evaluator gives: facts entered once."""
    if table is not ComparisonScore:
        return false()
    return and_(table.evaluator_id.is_(None), table.criterion_id.not_in(judged_criteria(comparison.id)))


def has_agreed_values(db: Session, comparison_id: uuid.UUID) -> bool:
    """Whether an agreed score or answer exists under a criterion that evaluators would score. It says nothing about evaluators'
    scores, so it may be asked while they are sealed."""
    ids = judged_criteria(comparison_id)
    return bool(db.scalar(select(or_(
        exists().where(ComparisonScore.criterion_id.in_(ids), ComparisonScore.evaluator_id.is_(None), has_value(ComparisonScore)),
        exists().where(ComparisonOptionJudgement.criterion_id.in_(ids), ComparisonOptionJudgement.evaluator_id.is_(None)),
    ))))


def is_withheld(comparison: OptionsComparison) -> bool:
    """Whether the evaluators' scores, and every result, are withheld."""
    return scores_sealed(comparison.scoring_mode, comparison.scoring_opened_at)


def agreed(table: Any, comparison: OptionsComparison) -> tuple[Any, Any]:
    """The conditions every read of agreed scores or option judgements applies: the agreed set only, and while the scores are
    sealed only the facts entered once."""
    return table.evaluator_id.is_(None), readable_scores(
        table.evaluator_id, sealed=is_withheld(comparison), own_evaluator_ids=(), reads_others=False,
        entered_once=entered_once(table, comparison),
    )


def counted(table: Any, comparison: OptionsComparison) -> tuple[Any, ...]:
    """The conditions of the agreed values the result uses. Where evaluators score, a proposed agreed value is not agreed; a
    proposed fact is used, and makes the result provisional."""
    independent = comparison.scoring_mode is ScoringMode.INDEPENDENT
    people_only = [or_(not_(unconfirmed(table)), entered_once(table, comparison))] if independent else []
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
    db: Session, comparison: OptionsComparison, options: Sequence[str], criteria: Sequence[ComparisonCriterion],
    *, cells: tuple[Collection[uuid.UUID], Collection[uuid.UUID]] | None = None,
) -> dict[Cell, CellSummary]:
    """What the evaluators' values of each cell come to. An evaluator's answers in pairs score the options they connect.

    Args:
        db: Active session (read only).
        comparison: A comparison whose scores are open; a sealed one has no summaries.
        options: Every option, in order.
        criteria: The criteria to summarise: every one that `cells` names, and those scored in pairs whose answers are wanted.
        cells: `(options, criteria)` to read scores of; every cell when `None`.
    """
    table, default = ComparisonScore, (comparison.scale_min, comparison.scale_max)
    thresholds = {
        str(c.id): difference_on(comparison.spread_threshold, default, scale_of(comparison, c), in_pairs=scored_in_pairs(c)) for c in criteria
    }
    highest_of = {str(c.id): scale_of(comparison, c)[1] for c in criteria}
    kinds = (AssessmentResult.PASS, AssessmentResult.FAIL, AssessmentResult.NOT_ASSESSED)
    found: dict[Cell, CellSummary] = {}
    for option_id, criterion_id, lowest, highest, mean, smallest, largest, texts, *counts in db.execute(
        # query-order-ok: a map
        select(
            cast(table.option_id, String), cast(table.criterion_id, String), func.min(table.score), func.max(table.score),
            func.avg(table.score), func.min(table.number_value), func.max(table.number_value), func.count(table.text_value),
            *(func.count().filter(table.result == kind) for kind in kinds),
        )
        .where(
            *_open_to_calculation(table, comparison), has_value(table),
            *([] if cells is None else [table.option_id.in_(cells[0]), table.criterion_id.in_(cells[1])]),
        )
        .group_by(table.option_id, table.criterion_id)
    ):
        found[(option_id, criterion_id)] = (
            CellSummary(score_summary(lowest, highest, mean, threshold=thresholds[criterion_id])) if mean is not None
            else CellSummary(
                results={kind: count for kind, count in zip(kinds, counts, strict=True) if count},
                number=smallest if smallest == largest else None, numbers_differ=smallest != largest, texts=texts,
            )
        )
    derived: dict[Cell, list[Decimal]] = {}
    answers = _judgements(db, [c.id for c in criteria if scored_in_pairs(c)], *_open_to_calculation(ComparisonOptionJudgement, comparison))
    for (_, criterion_id), given in answers.items():
        for option_id, score in judged_scores(options, given.judgements, highest_of[criterion_id])[0].items():
            derived.setdefault((option_id, criterion_id), []).append(stored_score(score))
    for cell, scores in derived.items():
        found[cell] = CellSummary(summarise(scores, threshold=thresholds[cell[1]]))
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
    withheld = is_withheld(comparison)
    highest_in_pairs = {c.id: scale_of(comparison, c)[1] for c in criteria if scored_in_pairs(c)}
    # Identifiers are read as text: a large matrix has tens of thousands of cells, and building a UUID for each costs more
    # than reading them.
    cells: dict[Cell, CellInput] = {}
    proposed: set[Cell] = set()
    for option_id, key, score, result, number, has_text, is_proposed in db.execute(
        # query-order-ok: a map
        select(
            cast(ComparisonScore.option_id, String), cast(ComparisonScore.criterion_id, String),
            ComparisonScore.score, ComparisonScore.result, ComparisonScore.number_value, ComparisonScore.text_value.is_not(None),
            unconfirmed(ComparisonScore),
        )
        .join(ComparisonCriterion, ComparisonCriterion.id == ComparisonScore.criterion_id)
        .where(
            ComparisonCriterion.comparison_id == comparison.id, has_value(ComparisonScore), *counted(ComparisonScore, comparison),
        )
    ):
        cells[option_id, key] = CellInput(score, result, number, has_text)
        if is_proposed:
            proposed.add((option_id, key))
    proposed_values = weights.proposed + len(proposed)
    if withheld:
        return Matrix(
            options, criteria, True, cells, weights, {}, {}, stage="scoring", proposed_cells=frozenset(proposed),
            proposed_values=proposed_values,
        )
    keys = [str(option.id) for option in options]
    answers = option_judgements(db, comparison, highest_in_pairs)
    for criterion_id, highest in highest_in_pairs.items():
        given = answers.get(str(criterion_id), Answers())
        proposed_values += given.proposed
        for key, score in judged_scores(keys, given.judgements, highest)[0].items():
            cell = (key, str(criterion_id))
            if cell not in cells:
                cells[cell] = CellInput(score)
                if given.proposed:
                    proposed.add(cell)
    settled: frozenset[Cell] = frozenset()
    evaluated: dict[Cell, CellSummary] = {}
    stage: Stage | None = None
    unagreed = 0
    if comparison.scoring_mode is ScoringMode.INDEPENDENT:
        by_evaluators = {str(c.id): needs_value(c) for c in criteria if given_by_evaluators(c)}
        settled = frozenset(cell for cell in cells if cell[1] in by_evaluators)
        evaluated = summaries(db, comparison, keys, criteria)
        for cell, summary in evaluated.items():
            if cell not in cells and summary.offer is not None:
                cells[cell] = summary.offer
        # An optional text or number needs agreement only where an evaluator gave one.
        needed = sum(by_evaluators.values())
        unagreed = len(options) * needed - sum(by_evaluators[key] for _, key in settled)
        unagreed += sum(not by_evaluators.get(cell[1], True) and cell not in settled for cell in evaluated)
        stage = "moderation" if unagreed else "agreed"
    unconnected = {
        str(criterion_id): apart for criterion_id in highest_in_pairs
        if (apart := [key for key in keys if (key, str(criterion_id)) not in cells])
    }
    return Matrix(
        options, criteria, False, cells, weights, unconnected, _results(comparison, keys, criteria, cells, weights),
        settled, evaluated, stage, unagreed, frozenset(proposed), proposed_values,
        points(keys, [input_of(c) for c in criteria], cells, default_scale=(comparison.scale_min, comparison.scale_max)),
    )


def scored_in_pairs(criterion: ComparisonCriterion) -> bool:
    """Whether the options are compared in pairs under the criterion."""
    return criterion.criterion_type is CriterionType.SCALE and criterion.score_method is ScoreMethod.PAIRWISE


def needs_value(criterion: ComparisonCriterion) -> bool:
    """Whether everybody who gives values under the criterion has to give one for each option: always for a judgement, and for a
    text or number where the criterion is mandatory or the number has a weight."""
    return value_is_needed(criterion.criterion_type, is_mandatory=criterion.is_mandatory, is_weighted=criterion.is_weighted)


def value_is_needed(criterion_type: CriterionType, *, is_mandatory: bool, is_weighted: bool) -> bool:
    """`needs_value` for the settings of a criterion."""
    return criterion_type in JUDGED_TYPES or is_mandatory or is_weighted


def needs_agreement(grid: Matrix, cell: Cell, criterion: ComparisonCriterion) -> bool:
    """Whether a cell of an open independent scoring still needs an agreed value."""
    return given_by_evaluators(criterion) and cell not in grid.agreed and (needs_value(criterion) or cell in grid.summaries)


def input_of(criterion: ComparisonCriterion, *, weight: Decimal | None = None) -> CriterionInput:
    """A criterion as the calculation needs it.

    Args:
        criterion: The criterion.
        weight: Takes the place of its stored weight, where it has one.
    """
    return CriterionInput(
        str(criterion.id), criterion.criterion_type, (weight or criterion.weight) if criterion.is_weighted else None,
        criterion.is_mandatory, criterion.minimum_score, own_scale(criterion), scored_in_pairs(criterion), criterion.pass_score,
        criterion.fail_score, number_scoring_of(criterion),
    )


def _results(
    comparison: OptionsComparison, keys: list[str], criteria: Sequence[ComparisonCriterion],
    cells: dict[Cell, CellInput], weights: Weights,
) -> dict[str, ItemResult]:
    """Each option's result; without usable weights an option has a state and no total."""
    inputs = [input_of(c, weight=None if weights.problem is None else Decimal(1)) for c in criteria]
    results = rank_items(keys, inputs, cells, scale_min=comparison.scale_min, scale_max=comparison.scale_max)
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


def sensitivities(comparison: OptionsComparison, matrix: Matrix) -> Sensitivities:
    """How far each weight can move before the result changes."""
    ranked = [option for option in matrix.ranked_order() if (r := matrix.results.get(str(option.id))) and r.state == "ranked"]
    shares = matrix.weights.shares
    counting = [input_of(c) for c in matrix.criteria if str(c.id) in shares]
    counted = counted_scores(
        [str(option.id) for option in matrix.options], counting, matrix.cells, default_scale=(comparison.scale_min, comparison.scale_max),
    )
    scores = {
        str(option.id): {c.key: float(counted.get((str(option.id), c.key), 0)) for c in counting} for option in ranked
    }
    recommended = [str(option.id) for option in matrix.options if option.is_recommended]
    return Sensitivities(
        sensitivity(shares, scores, [str(ranked[0].id)]) if ranked else None, sensitivity(shares, scores, recommended),
    )
