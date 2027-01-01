"""
Module: modules.decisions.comparisons.judging

The next pair a person should judge, for the browser and for an AI client that asks people.

Responsibilities:
- `weight_question`: about two criteria.
- `option_question`: about two options under a criterion, for the agreed answers or an evaluator's own.

Design decisions:
- The question is chosen from people's answers alone. A pair that only an AI client has judged is still to be asked, and nothing
  the client proposed affects which pair comes next.
- It says neither that a proposal exists, nor how the items stand, nor why the pair was chosen, because each would steer the
  answer. The two items are in the order they are listed in.
- While evaluators' scores are withheld a question about agreed answers is refused in the same words as the answer would be.

Dependencies: `matrix`, `parts`, `scoring.require_open`, `evaluators`, `services.pairwise`.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from typing import Any

from sqlalchemy import not_, select
from sqlalchemy.orm import Session

from app.models.assessment import CriterionKind, WeightingMethod
from app.modules.decisions.comparisons import edits, evaluators, matrix, submissions
from app.modules.decisions.comparisons.models import (
    ComparisonCriterion,
    ComparisonEvaluator,
    ComparisonOption,
    ComparisonOptionJudgement,
    OptionsComparison,
)
from app.modules.decisions.comparisons.part_schemas import JudgingQuestion, QuestionItem, StrengthOut
from app.modules.decisions.comparisons.parts import conflict
from app.modules.decisions.comparisons.scoring import require_assigned, require_open
from app.services.assessment import unconfirmed
from app.services.pairwise import STRENGTH_LABELS, Judgement

_SCALE = [StrengthOut(strength=strength, label=label) for strength, label in STRENGTH_LABELS.items()]


def _item(row: ComparisonCriterion | ComparisonOption) -> QuestionItem:
    return QuestionItem(id=row.id, label=row.label, description=row.description)


def _question(
    db: Session, comparison: OptionsComparison, table: type[ComparisonCriterion] | type[ComparisonOption], ids: Sequence[uuid.UUID],
    answers: Sequence[Judgement], criterion: ComparisonCriterion | None,
) -> JudgingQuestion:
    """The next question over `ids`, given the people's answers.

    Raises:
        HTTPException: 409 when there are more items than one set of answers may hold.
    """
    keys = [str(i) for i in ids]
    noun = "criteria" if criterion is None else "options"
    result = matrix.judged(keys, answers)
    if keys and result is None:
        raise conflict(f"There are more {noun} than one set of pairwise judgements may hold.")
    asked = result.next_question if result else None
    rows: Iterable[ComparisonCriterion | ComparisonOption] = db.scalars(  # query-order-ok: a map
        select(table).where(table.id.in_([uuid.UUID(asked.first), uuid.UUID(asked.second)]))
    ) if asked else []
    found = {row.id: row for row in rows}
    first, second = (_item(found[uuid.UUID(key)]) for key in (asked.first, asked.second)) if asked else (None, None)
    if first is None or second is None:
        text = f"Every pair of {noun} is judged." if len(keys) > 1 else f"There are not enough {noun} to compare."
    elif criterion is None:
        text = f'Which criterion matters more, "{first.label}" or "{second.label}", and by how much? They may matter equally.'
    else:
        text = f'Under "{criterion.label}", which is better, "{first.label}" or "{second.label}", and by how much? They may be equal.'
    return JudgingQuestion(
        row_version=comparison.row_version, text=text, first=first, second=second, criterion=_item(criterion) if criterion else None,
        scale=_SCALE, answered_pairs=result.judged if result else 0, total_pairs=result.total if result else 0,
        unconnected_items=len(result.missing) if result else 0, is_settled=result.settled if result else True,
    )


def weight_question(db: Session, comparison: OptionsComparison) -> JudgingQuestion:
    """The next question about which criterion matters more.

    Raises:
        HTTPException: 409 when the weights do not come from pairwise answers, the comparison is no longer being worked on, or there
            are too many criteria.
    """
    edits.require_unlocked(comparison)
    if comparison.weighting_method is not WeightingMethod.PAIRWISE:
        raise conflict("The weights do not come from pairwise judgements. Change the weighting method to judge the criteria in pairs.")
    ids = [c.id for c in matrix.criteria_of(db, comparison.id) if c.kind is CriterionKind.WEIGHTED]
    answers = matrix.weight_judgements(db, ids, people_only=True).judgements
    return _question(db, comparison, ComparisonCriterion, ids, answers, None)


def option_question(
    db: Session, comparison: OptionsComparison, criterion: ComparisonCriterion, evaluator: ComparisonEvaluator | None = None,
) -> JudgingQuestion:
    """The next question about which option is better under a criterion scored in pairs.

    Args:
        db: Active session (read only).
        comparison: The comparison.
        criterion: The criterion; the caller has checked that it is scored in pairs.
        evaluator: Whose answers it continues; the agreed ones when `None`. The caller has checked that the person is the
            evaluator.

    Raises:
        HTTPException: 409 when an answer could not be recorded: the comparison is no longer being worked on, agreed answers
            are withheld, the evaluator has submitted, or there are too many options; 403 for a criterion not assigned to
            the evaluator.
    """
    edits.require_unlocked(comparison)
    table = ComparisonOptionJudgement
    whose: tuple[Any, ...]
    if evaluator is None:
        require_open(comparison)
        whose = matrix.agreed(table, comparison)
    else:
        evaluators.require_scoring(evaluator, comparison)
        require_assigned(db, evaluator, [criterion], {criterion.id})
        whose = (table.evaluator_id == evaluator.id,)
    answers = [
        Judgement(str(preferred), str(other), strength) for preferred, other, strength in db.execute(
            select(table.preferred_id, table.other_id, table.strength)
            .where(table.criterion_id == criterion.id, not_(unconfirmed(table)), *whose).order_by(table.id)
        ).tuples()
    ]
    return _question(db, comparison, ComparisonOption, submissions.option_ids(db, comparison.id), answers, criterion)
