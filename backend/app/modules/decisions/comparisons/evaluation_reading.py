"""
Module: modules.decisions.comparisons.evaluation_reading

Independent scoring as one reader sees it: the evaluators, an evaluator's own scores and the cells to agree.

Responsibilities:
- `evaluators_out`: who scores, what, and who has submitted.
- `evaluator_scores`: a page of one evaluator's scores.
- `moderation_page`: a page of cells with what the evaluators gave, their range and mean, and the agreed value.

Design decisions:
- Every single score is read through `Reader.readable`, so a sealed one never leaves the database for anyone but its evaluator.
- Who gave which score, and the lowest and highest of a cell, are for those who take part (moderators, editors and evaluators).
  Another reader sees the mean, the spread and the agreed value.
- A proposal of an AI client is shown as one. A score calculated from pairwise answers rests on those the evaluator gave or
  confirmed.
- How many scores an evaluator has still to give is told to that evaluator only.
- A page reads the text of its own cells only; the counts cover the whole comparison.

Dependencies: `evaluators` (`Reader`), `matrix`, `references`, `reading`, `submissions`.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import not_, select, tuple_
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.decisions.comparisons import edits, matrix, submissions
from app.modules.decisions.comparisons.evaluators import Reader
from app.modules.decisions.comparisons.models import (
    ComparisonCriterion,
    ComparisonEvaluator,
    ComparisonOption,
    ComparisonOptionJudgement,
    ComparisonScore,
    OptionsComparison,
)
from app.modules.decisions.comparisons.part_schemas import (
    CellOut,
    EvaluatorOut,
    EvaluatorScoresPage,
    EvaluatorScoresRow,
    EvaluatorsOut,
    EvaluatorValueOut,
    ModerationCell,
    ModerationPage,
)
from app.modules.decisions.comparisons.parts import conflict
from app.modules.decisions.comparisons.reading import people, recorders, standing
from app.modules.decisions.comparisons.references import Names, Role, read
from app.services.assessment import CellInput, is_provisional, stored_score, unconfirmed
from app.services.principals import principal_labels, principal_ref

ModerationShow = Literal["all", "unagreed", "marked"]


def evaluators_out(db: Session, comparison: OptionsComparison, reader: Reader) -> EvaluatorsOut:
    """The evaluators and where the scoring stands."""
    rows = submissions.evaluators_of(db, comparison.id)
    criteria = matrix.criteria_of(db, comparison.id)
    scored = submissions.assigned(db, rows, criteria)
    labels = principal_labels(db, [principal_ref(e.evaluator_type, e.evaluator_id) for e in rows]) if rows else {}
    names = people(db, [comparison.scoring_opened_by_id, *(e.submitted_by_id for e in rows)])
    own = {e.id for e in reader.own}
    stage = matrix.load(db, comparison).stage
    return EvaluatorsOut(
        row_version=comparison.row_version, scoring_mode=comparison.scoring_mode, scoring_stage=stage,
        opened_at=comparison.scoring_opened_at, opened_by_id=comparison.scoring_opened_by_id,
        opened_by_name=names.get(comparison.scoring_opened_by_id) if comparison.scoring_opened_by_id else None,
        opened_reason=comparison.scoring_opened_reason, rescored_after_opening=comparison.rescored_after_opening,
        may_moderate=reader.may_moderate, may_edit=reader.may_edit,
        items=[
            EvaluatorOut(
                id=e.id, evaluator=labels[(e.evaluator_type, e.evaluator_id)], all_criteria=e.all_criteria,
                criterion_ids=[c.id for c in scored[e.id]], is_own=e.id in own, submitted_at=e.submitted_at,
                submitted_by_id=e.submitted_by_id, submitted_by_name=names.get(e.submitted_by_id) if e.submitted_by_id else None,
                withdrawn_at=e.withdrawn_at, withdrawn_reason=e.withdrawn_reason if reader.is_involved else None,
                missing=submissions.missing(db, e, scored[e.id]) if e.id in own else None,
            )
            for e in rows
        ],
    )


def evaluator_scores(
    db: Session, project: Project, comparison: OptionsComparison, evaluator: ComparisonEvaluator, reader: Reader, user: User,
    *, limit: int, offset: int,
) -> EvaluatorScoresPage:
    """A page of options as the evaluator scored them. The caller has checked that the reader may read them.

    Args:
        db: Active session (read only).
        project / comparison: The comparison and its project.
        evaluator: Whose scores.
        reader: The reader's place in the scoring.
        user: The reader, for the evidence they may view.
        limit / offset: The page.
    """
    criteria = submissions.assigned(db, [evaluator], matrix.criteria_of(db, comparison.id))[evaluator.id]
    options = db.execute(
        select(ComparisonOption.id, ComparisonOption.label).where(ComparisonOption.comparison_id == comparison.id)
        .order_by(ComparisonOption.position, ComparisonOption.id)
    ).tuples().all()
    shown = options[offset:offset + limit]
    ids = [option_id for option_id, _ in shown]
    scores = {(s.option_id, s.criterion_id): s for s in db.scalars(select(ComparisonScore).where(  # query-order-ok: a map
        ComparisonScore.option_id.in_(ids), ComparisonScore.evaluator_id == evaluator.id, reader.readable(ComparisonScore),
    ))}
    evidence = read(db, project, comparison, Names(db, project, user.id), Role.EVIDENCE, [s.id for s in scores.values()])
    names = people(db, recorders(scores.values()))
    keys = [str(option_id) for option_id, _ in options]
    derived = _derived(db, comparison, reader, [evaluator.id], [c for c in criteria if matrix.scored_in_pairs(c)], keys)

    def cell(option_id: uuid.UUID, criterion: ComparisonCriterion) -> CellOut:
        if matrix.scored_in_pairs(criterion):
            return CellOut(
                criterion_id=criterion.id, score=derived.get((evaluator.id, criterion.id, str(option_id))), is_derived=True,
            )
        score = scores.get((option_id, criterion.id))
        if score is None:
            return CellOut(criterion_id=criterion.id)
        return CellOut(
            criterion_id=criterion.id, score=score.score, result=score.result, text_value=score.text_value,
            number_value=score.number_value, rationale=score.rationale, **standing(score, names),
            needs_reassessment_since=score.needs_reassessment_since, evidence=evidence.by_owner.get(score.id, []),
            hidden_evidence=evidence.hidden.get(score.id, 0),
        )

    return EvaluatorScoresPage(
        row_version=comparison.row_version, evaluator_id=evaluator.id, total_count=len(options),
        is_editable=(
            reader.sealed and evaluator.id in {e.id for e in reader.own} and evaluator.submitted_at is None
            and evaluator.withdrawn_at is None and not edits.is_locked(comparison)
        ),
        items=[
            EvaluatorScoresRow(option_id=option_id, label=label, cells=[cell(option_id, criterion) for criterion in criteria])
            for option_id, label in shown
        ],
    )


def _derived(
    db: Session, comparison: OptionsComparison, reader: Reader, evaluator_ids: Collection[uuid.UUID],
    criteria: Collection[ComparisonCriterion], options: list[str],
) -> dict[tuple[uuid.UUID, uuid.UUID, str], Decimal]:
    """The scores that the pairwise answers the evaluators gave or confirmed come to, by evaluator, criterion and option."""
    if not criteria or not evaluator_ids:
        return {}
    highest = {c.id: matrix.scale_of(comparison, c)[1] for c in criteria}
    table = ComparisonOptionJudgement
    answers: dict[tuple[uuid.UUID, uuid.UUID], list[matrix.Judgement]] = {}
    for evaluator_id, criterion_id, preferred, other, strength in db.execute(
        select(table.evaluator_id, table.criterion_id, table.preferred_id, table.other_id, table.strength).where(
            table.criterion_id.in_(highest), table.evaluator_id.in_(evaluator_ids), not_(unconfirmed(table)),
            reader.readable(table),
        ).order_by(table.id)
    ).tuples():
        if evaluator_id is not None:
            answers.setdefault((evaluator_id, criterion_id), []).append(matrix.Judgement(str(preferred), str(other), strength))
    return {
        (evaluator_id, criterion_id, option): stored_score(score) for (evaluator_id, criterion_id), given in answers.items()
        for option, score in matrix.judged_scores(options, given, highest[criterion_id])[0].items()
    }


def moderation_page(
    db: Session, project: Project, comparison: OptionsComparison, reader: Reader, user: User, *, show: ModerationShow, limit: int,
    offset: int,
) -> ModerationPage:
    """A page of cells with the evaluators' values and the agreed one.

    Args:
        db: Active session (read only).
        project / comparison: The comparison and its project.
        reader: The reader's place in the scoring.
        user: The reader, for the evidence they may view.
        show: Every cell, those with no agreed value, or those the evaluators differ on.
        limit / offset: The page.

    Raises:
        HTTPException: 409 while the scores are sealed, or where there is no independent scoring.
    """
    grid = matrix.load(db, comparison)
    if grid.stage is None:
        raise conflict("This comparison is scored directly, so there is nothing to moderate.")
    if grid.withheld:
        raise conflict("The evaluators' scores have not been opened yet.")
    marked = {key for key, summary in grid.summaries.items() if summary.marked}
    criteria = [c for c in grid.criteria if matrix.given_by_evaluators(c)]
    cells = [
        (option, criterion) for option in grid.options for criterion in criteria
        if show == "all" or ((str(option.id), str(criterion.id)) in marked if show == "marked"
                             else matrix.needs_agreement(grid, (str(option.id), str(criterion.id)), criterion))
    ]
    return ModerationPage(
        row_version=comparison.row_version, scoring_stage=grid.stage, shows_individual=reader.reads_individual,
        spread_threshold=comparison.spread_threshold, cell_count=len(grid.options) * len(criteria), unagreed_cells=grid.unagreed,
        marked_cells=len(marked), total_count=len(cells),
        items=moderation_cells(db, project, comparison, reader, Names(db, project, user.id), grid, cells[offset:offset + limit]),
    )


def moderation_cells(
    db: Session, project: Project, comparison: OptionsComparison, reader: Reader, names: Names, grid: matrix.Matrix,
    shown: list[tuple[matrix.OptionRow, ComparisonCriterion]],
) -> list[ModerationCell]:
    """Cells with what the evaluators gave and what was agreed.

    Args:
        db: Active session (read only).
        project / comparison: The comparison, whose scores are open, and its project.
        reader: The reader's place in the scoring.
        names: The reader's view of the evidence.
        grid: The comparison's matrix.
        shown: The cells, in the order to return them.
    """
    pairs = [(option.id, criterion.id) for option, criterion in shown]
    recorded = {
        (s.option_id, s.criterion_id): s for s in db.scalars(  # query-order-ok: a map
            select(ComparisonScore).where(
                tuple_(ComparisonScore.option_id, ComparisonScore.criterion_id).in_(pairs), *matrix.agreed(ComparisonScore, comparison),
            )
        )
    } if pairs else {}
    values = _values(db, project, comparison, reader, names, grid, shown) if reader.reads_individual and shown else {}

    items: list[ModerationCell] = []
    for option, criterion in shown:
        key = (str(option.id), str(criterion.id))
        summary = grid.summaries.get(key, matrix.CellSummary())
        settled = grid.cells[key] if key in grid.agreed else CellInput()
        offer = summary.offer
        numbers = summary.scores
        held = recorded.get((option.id, criterion.id))
        proposal = held if held is not None and is_provisional(held.basis, held.confirmed_at) else None
        scale = matrix.scale_of(comparison, criterion)
        items.append(ModerationCell(
            option_id=option.id, option_label=option.label, criterion_id=criterion.id, criterion_label=criterion.label,
            criterion_type=criterion.criterion_type, unit=criterion.unit, scale_min=scale[0], scale_max=scale[1],
            lowest=numbers.lowest if numbers and reader.reads_individual else None,
            highest=numbers.highest if numbers and reader.reads_individual else None, mean=numbers.mean if numbers else None,
            spread=numbers.spread if numbers else None, unanimous_result=offer.result if offer else None,
            unanimous_number=offer.number if offer else None, is_marked=summary.marked, is_agreed=key in grid.agreed,
            needs_agreement=matrix.needs_agreement(grid, key, criterion), agreed_score=settled.score, agreed_result=settled.result,
            agreed_text=held.text_value if held is not None and proposal is None else None, agreed_number=settled.number,
            agreed_rationale=held.rationale if held is not None and proposal is None else None,
            proposed_score=proposal.score if proposal else None, proposed_result=proposal.result if proposal else None,
            proposed_text=proposal.text_value if proposal else None, proposed_number=proposal.number_value if proposal else None,
            proposed_rationale=proposal.rationale if proposal else None, values=values.get((option.id, criterion.id), []),
        ))
    return items


def _values(
    db: Session, project: Project, comparison: OptionsComparison, reader: Reader, names: Names, grid: matrix.Matrix,
    shown: list[tuple[matrix.OptionRow, ComparisonCriterion]],
) -> dict[tuple[uuid.UUID, uuid.UUID], list[EvaluatorValueOut]]:
    """What each evaluator gave the cells of a page, in the evaluators' order."""
    rows = submissions.evaluators_of(db, comparison.id)
    pairs = [(option.id, criterion.id) for option, criterion in shown if not matrix.scored_in_pairs(criterion)]
    scores = {
        (s.option_id, s.criterion_id, s.evaluator_id): s for s in db.scalars(select(ComparisonScore).where(  # query-order-ok: a map
            tuple_(ComparisonScore.option_id, ComparisonScore.criterion_id).in_(pairs), ComparisonScore.evaluator_id.is_not(None),
            reader.readable(ComparisonScore),
        ))
    } if pairs else {}
    evidence = read(db, project, comparison, names, Role.EVIDENCE, [s.id for s in scores.values()])
    in_pairs = {c.id: c for _, c in shown if matrix.scored_in_pairs(c)}
    keys = [str(option.id) for option in grid.options]
    derived = _derived(db, comparison, reader, [e.id for e in rows], in_pairs.values(), keys)
    found: dict[tuple[uuid.UUID, uuid.UUID], list[EvaluatorValueOut]] = {}
    for option, criterion in shown:
        listed = found.setdefault((option.id, criterion.id), [])
        for e in rows:
            about: dict[str, Any] = {"evaluator_id": e.id, "is_counted": e.withdrawn_at is None, "is_submitted": e.submitted_at is not None}
            if criterion.id in in_pairs:
                own = derived.get((e.id, criterion.id, str(option.id)))
                if own is not None:
                    listed.append(EvaluatorValueOut(**about, score=own))
                continue
            score = scores.get((option.id, criterion.id, e.id))
            if score is not None:
                proposed = is_provisional(score.basis, score.confirmed_at)
                listed.append(EvaluatorValueOut(
                    **{**about, "is_counted": about["is_counted"] and not proposed}, is_proposed=proposed,
                    score=score.score, result=score.result, text_value=score.text_value, number_value=score.number_value,
                    rationale=score.rationale, needs_reassessment_since=score.needs_reassessment_since,
                    evidence=evidence.by_owner.get(score.id, []), hidden_evidence=evidence.hidden.get(score.id, 0),
                ))
    return found
