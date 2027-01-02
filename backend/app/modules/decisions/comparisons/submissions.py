"""
Module: modules.decisions.comparisons.submissions

What each evaluator has to score, how far they have come, and the submissions a later change of the comparison reopens.

Responsibilities:
- `assigned`: the criteria each evaluator scores.
- `missing`: the assigned criteria an evaluator has not finished.
- `evaluators_at_work`: the evaluators that a deleted group has to be replaced as.
- `check_evaluator_count`: the server's ceiling.
- `reopen_submissions`: returns submissions to their evaluators when an option or criterion is added or changed.

Design decisions:
- Only an evaluator is told what they have not scored yet. Everyone else is told who has submitted.
- A reopened submission keeps its scores, so the evaluator adds only what is new. The person who made the change is told which
  evaluators are affected.
- What an AI client proposed for an evaluator is still to be scored until the evaluator confirms it.
- "Not assessed" is an answer to a Pass or Fail criterion, so it does not stop a submission, and neither does an optional text or
  number left empty.
- A text or number that is entered once belongs to no evaluator, so it is not among what anyone is assigned.

Dependencies: `matrix`, `services.principals`.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Iterable, Sequence
from typing import TYPE_CHECKING, Any

from fastapi import HTTPException, status
from sqlalchemy import ColumnElement, and_, func, not_, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.assessment import CriterionType, ScoringMode
from app.modules.decisions.comparisons import matrix
from app.modules.decisions.comparisons.models import (
    ComparisonCriterion,
    ComparisonEvaluator,
    ComparisonEvaluatorCriterion,
    ComparisonOption,
    ComparisonOptionJudgement,
    ComparisonScore,
    OptionsComparison,
)
from app.services.assessment import has_value, unconfirmed
from app.services.pairwise import Judgement
from app.services.principals import label_of, principal_labels, principal_ref

if TYPE_CHECKING:
    from app.modules.decisions.comparisons.parts import Work


def evaluators_of(db: Session, comparison_id: uuid.UUID) -> list[ComparisonEvaluator]:
    """The comparison's evaluators, withdrawn ones included, in the order they were added."""
    return list(db.scalars(
        select(ComparisonEvaluator).where(ComparisonEvaluator.comparison_id == comparison_id)
        .order_by(ComparisonEvaluator.created_at, ComparisonEvaluator.id)
    ))


def evaluators_at_work() -> ColumnElement[bool]:
    """`PrincipalReference.live_filter`: evaluators who have scores still to give. Every other row keeps the id of a group that is
    deleted, because its scores are submitted or have been read and are part of the evidence."""
    scoring = select(OptionsComparison.id).where(
        OptionsComparison.scoring_mode == ScoringMode.INDEPENDENT, OptionsComparison.scoring_opened_at.is_(None),
        OptionsComparison.rescored_after_opening.is_(False),
    )
    return and_(
        ComparisonEvaluator.submitted_at.is_(None), ComparisonEvaluator.withdrawn_at.is_(None),
        ComparisonEvaluator.comparison_id.in_(scoring),
    )


def check_evaluator_count(count: int) -> None:
    """Refuses more evaluators than the server allows.

    Raises:
        HTTPException: 422 naming the ceiling.
    """
    ceiling = get_settings().assessment_max_evaluators
    if count > ceiling:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"A comparison may have at most {ceiling:,} evaluators on this server.",
        )


def names_of(db: Session, evaluators: Iterable[ComparisonEvaluator]) -> dict[uuid.UUID, str]:
    """The display name of each evaluator, by the evaluator's row id."""
    rows = list(evaluators)
    labels = principal_labels(db, [principal_ref(e.evaluator_type, e.evaluator_id) for e in rows]) if rows else {}
    return {e.id: found.label if (found := label_of(labels, e.evaluator_type, e.evaluator_id)) else "Unknown" for e in rows}


def listed(names: Iterable[str]) -> str:
    """Names as a sentence lists them, the first ten written out."""
    ordered = sorted(names, key=str.lower)
    return ", ".join(ordered[:10]) + (f" and {len(ordered) - 10} more" if len(ordered) > 10 else "")


def said(evaluator: ComparisonEvaluator) -> dict[str, str]:
    """An evaluator as an audit event names one: without the display name, because the event outlives the person."""
    return {"type": evaluator.evaluator_type, "id": str(evaluator.evaluator_id)}


def assigned(
    db: Session, evaluators: Sequence[ComparisonEvaluator], criteria: Sequence[ComparisonCriterion],
) -> dict[uuid.UUID, list[ComparisonCriterion]]:
    """The criteria each evaluator scores, in display order, by the evaluator's row id. Those entered once are left out."""
    scored = [c for c in criteria if matrix.given_by_evaluators(c)]
    limited = [e.id for e in evaluators if not e.all_criteria]
    chosen: dict[uuid.UUID, set[uuid.UUID]] = {}
    if limited:
        for evaluator_id, criterion_id in db.execute(  # query-order-ok: a map of sets
            select(ComparisonEvaluatorCriterion.evaluator_id, ComparisonEvaluatorCriterion.criterion_id)
            .where(ComparisonEvaluatorCriterion.evaluator_id.in_(limited))
        ).tuples():
            chosen.setdefault(evaluator_id, set()).add(criterion_id)
    return {
        e.id: list(scored) if e.all_criteria else [c for c in scored if c.id in chosen.get(e.id, ())] for e in evaluators
    }


def option_ids(db: Session, comparison_id: uuid.UUID) -> list[uuid.UUID]:
    """The comparison's options, in order."""
    return list(db.scalars(
        select(ComparisonOption.id).where(ComparisonOption.comparison_id == comparison_id)
        .order_by(ComparisonOption.position, ComparisonOption.id)
    ))


def missing(db: Session, evaluator: ComparisonEvaluator, criteria: Sequence[ComparisonCriterion]) -> dict[uuid.UUID, int]:
    """How many options the evaluator has still to score under each of `criteria`; a finished criterion is absent.

    Args:
        db: Active session (read only).
        evaluator: The evaluator.
        criteria: The criteria they score.
    """
    options = option_ids(db, evaluator.comparison_id)
    criteria = [c for c in criteria if matrix.needs_value(c)]
    ids = [c.id for c in criteria]
    counts = {
        criterion_id: count for criterion_id, count in db.execute(  # query-order-ok: a map
            select(ComparisonScore.criterion_id, func.count()).where(
                ComparisonScore.evaluator_id == evaluator.id, ComparisonScore.criterion_id.in_(ids),
                has_value(ComparisonScore), not_(unconfirmed(ComparisonScore)),
            ).group_by(ComparisonScore.criterion_id)
        ).tuples()
    }
    in_pairs = [c.id for c in criteria if matrix.scored_in_pairs(c)]
    answers: dict[uuid.UUID, list[Judgement]] = {}
    if in_pairs:
        table = ComparisonOptionJudgement
        for criterion_id, preferred, other, strength in db.execute(
            select(table.criterion_id, table.preferred_id, table.other_id, table.strength)
            .where(table.evaluator_id == evaluator.id, table.criterion_id.in_(in_pairs), not_(unconfirmed(table)))
            .order_by(table.id)
        ).tuples():
            answers.setdefault(criterion_id, []).append(Judgement(str(preferred), str(other), strength))
    keys = [str(option_id) for option_id in options]
    left: dict[uuid.UUID, int] = {}
    for criterion in criteria:
        if matrix.scored_in_pairs(criterion):
            # One option has nothing to be compared with.
            apart = 0 if len(keys) < 2 else len(matrix.judged_scores(keys, answers.get(criterion.id, []), 1)[1])
        else:
            apart = len(options) - counts.get(criterion.id, 0)
        if apart:
            left[criterion.id] = apart
    return left


def reopen_submissions(
    work: Work, cause: str, *, criterion_ids: Collection[uuid.UUID] | None = None, in_pairs_only: bool = False,
) -> dict[str, Any]:
    """Returns the submissions that a change leaves incomplete, or resting on something else, to their evaluators.

    Call it only while evaluators score; it does nothing once their scores are open or where one score per cell is entered
    directly.

    Args:
        work: The change; it receives a notice naming the evaluators.
        cause: What was changed, as the start of the notice ("An option was added").
        criterion_ids: Only evaluators who score one of these; every evaluator with a criterion when `None`.
        in_pairs_only: Only evaluators who compare the options in pairs under a criterion.

    Returns:
        The part of the change's audit detail that names the evaluators; empty when none is affected.
    """
    if not matrix.is_withheld(work.comparison):
        return {}
    submitted = [
        e for e in evaluators_of(work.db, work.comparison.id) if e.submitted_at is not None and e.withdrawn_at is None
    ]
    if not submitted:
        return {}
    scored = assigned(work.db, submitted, matrix.criteria_of(work.db, work.comparison.id))
    affected = [
        e for e in submitted if any(
            (criterion_ids is None or c.id in criterion_ids) and (not in_pairs_only or matrix.scored_in_pairs(c))
            for c in scored[e.id]
        )
    ]
    if not affected:
        return {}
    for evaluator in affected:
        evaluator.submitted_at = evaluator.submitted_by_id = None
    work.db.flush()
    names = listed(names_of(work.db, affected).values())
    work.notices.append(f"{cause}, so these evaluators have to complete and submit their scores again: {names}.")
    return {"submissions_reopened": [said(e) for e in affected]}


_VALUE_NAMES = {
    CriterionType.SCALE: "score", CriterionType.PASS_FAIL: "result", CriterionType.TEXT: "text", CriterionType.NUMBER: "number",
}


def value_kind(criterion: ComparisonCriterion) -> str:
    """What an evaluator gives under the criterion, as a refusal names it."""
    if matrix.scored_in_pairs(criterion):
        return "not yet connected by the judgements given or confirmed"
    return f"without a {_VALUE_NAMES[criterion.criterion_type]} given or confirmed"
