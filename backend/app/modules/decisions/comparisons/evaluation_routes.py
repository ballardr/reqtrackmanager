"""
Module: modules.decisions.comparisons.evaluation_routes

The project API of independent scoring, below `/comparisons/{comparison_id}`.

Responsibilities:
- `/evaluators`: who scores, which criteria, and withdrawing and reinstating an evaluator.
- `/evaluators/{id}/scores`, `/judgements`, `/submit`, `/withdraw-submission`: an evaluator's own work.
- `/scoring/open`, `/scoring/reopen`: opening the scores for moderation, and sealing them again.
- `/moderation`: the cells with what the evaluators gave and what was agreed.

Design decisions:
- An evaluator's own writes need only the right to read the comparison and to be the evaluator, or a member of the group that
  is one. No role, owner and administrator included, stands in for that.
- Managing evaluators needs the right to edit or to moderate. Opening, reopening and withdrawing an evaluator need the right to
  moderate.
- Every write locks the comparison's row, so scores cannot be entered while they are being opened.

Dependencies: `evaluators` and `scoring` (writes), `evaluation_reading` (responses), `part_routes` (the locked request).
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.modules.decisions.comparisons import edits, evaluation_reading, evaluators, reading, scoring, service
from app.modules.decisions.comparisons.models import ComparisonEvaluator, ComparisonOptionJudgement
from app.modules.decisions.comparisons.part_routes import changed, criterion_in_pairs, locked
from app.modules.decisions.comparisons.part_schemas import (
    Assignment,
    EvaluatorAdd,
    EvaluatorsAdded,
    EvaluatorScoresPage,
    EvaluatorsOut,
    EvaluatorWithdraw,
    JudgementsOut,
    JudgementsSaved,
    JudgementsUpdate,
    ModerationPage,
    PartsChanged,
    ScoresUpdate,
    ScoringOpen,
    ScoringReopen,
)
from app.modules.decisions.comparisons.parts import Work
from app.modules.decisions.comparisons.project_routes import require_view
from app.services.lookups import project_or_404

router = APIRouter(prefix="/comparisons/{comparison_id}", tags=["decisions-comparisons"])

_EVALUATOR = "/evaluators/{evaluator_id}"


def _managing(work: Work = Depends(locked)) -> Work:
    """A change to who evaluates, by whoever may edit or moderate the comparison.

    Raises:
        HTTPException: 404, 403 or 409.
    """
    if not service.may_edit(work.db, work.actor, work.project, work.comparison):
        service.require_moderate(work.db, work.actor, work.project, work.comparison)
    edits.require_unlocked(work.comparison)
    return work


def _moderating(work: Work = Depends(locked)) -> Work:
    """A moderator's change.

    Raises:
        HTTPException: 404, 403 or 409.
    """
    service.require_moderate(work.db, work.actor, work.project, work.comparison)
    edits.require_unlocked(work.comparison)
    return work


def own_evaluator(evaluator_id: UUID, work: Work = Depends(locked)) -> tuple[Work, ComparisonEvaluator]:
    """An evaluator's change to their own scores.

    Raises:
        HTTPException: 404, 403 or 409.
    """
    evaluator = evaluators.evaluator_or_404(work.db, work.comparison.id, evaluator_id)
    evaluators.require_own(work.db, work.actor, work.project, work.comparison, evaluator)
    edits.require_unlocked(work.comparison)
    return work, evaluator


# --- evaluators -------------------------------------------------------------------------------------------------------


@router.get("/evaluators", response_model=EvaluatorsOut)
def list_evaluators(
    project_id: UUID, comparison_id: UUID, current_user: User = Depends(require_view), db: Session = Depends(get_db),
):
    """Who scores the comparison, which criteria, and who has submitted. An evaluator also reads what they have left to score."""
    comparison = edits.comparison_or_404(db, project_id, comparison_id)
    reader = evaluators.reader_of(db, current_user, project_or_404(db, project_id), comparison)
    return evaluation_reading.evaluators_out(db, comparison, reader)


@router.post("/evaluators", response_model=EvaluatorsAdded, status_code=status.HTTP_201_CREATED)
def add_evaluators(payload: EvaluatorAdd, work: Work = Depends(_managing)):
    """Adds a person, a group that gives one set of scores, or each present member of a group. Only while evaluators score."""
    ids = [evaluator.id for evaluator in evaluators.add_evaluators(work, payload)]
    return EvaluatorsAdded(evaluator_ids=ids, **changed(work).model_dump())


@router.put(_EVALUATOR, response_model=PartsChanged)
def update_evaluator(evaluator_id: UUID, payload: Assignment, work: Work = Depends(_managing)):
    """Changes which criteria an evaluator scores. Anything they entered under a criterion taken away is deleted."""
    evaluators.update_evaluator(work, evaluators.evaluator_or_404(work.db, work.comparison.id, evaluator_id), payload)
    return changed(work)


@router.delete(_EVALUATOR, response_model=PartsChanged)
def remove_evaluator(evaluator_id: UUID, work: Work = Depends(_managing)):
    """Removes an evaluator who has not submitted, with anything they entered. 409 once their scores are submitted or read."""
    evaluators.remove_evaluator(work, evaluators.evaluator_or_404(work.db, work.comparison.id, evaluator_id))
    return changed(work)


@router.post(f"{_EVALUATOR}/withdraw", response_model=PartsChanged)
def withdraw_evaluator(evaluator_id: UUID, payload: EvaluatorWithdraw, work: Work = Depends(_moderating)):
    """Leaves an evaluator's scores out of the mean and the spread, with a reason. The scores are kept."""
    evaluators.withdraw(work, evaluators.evaluator_or_404(work.db, work.comparison.id, evaluator_id), payload.reason)
    return changed(work)


@router.post(f"{_EVALUATOR}/reinstate", response_model=PartsChanged)
def reinstate_evaluator(evaluator_id: UUID, work: Work = Depends(_moderating)):
    """Counts a withdrawn evaluator's scores again."""
    evaluators.reinstate(work, evaluators.evaluator_or_404(work.db, work.comparison.id, evaluator_id))
    return changed(work)


# --- an evaluator's own scores ----------------------------------------------------------------------------------------


def readable_evaluator(
    evaluator_id: UUID, project_id: UUID, comparison_id: UUID, current_user: User = Depends(require_view),
    db: Session = Depends(get_db),
) -> tuple[ComparisonEvaluator, evaluators.Reader]:
    """An evaluator whose scores the caller may read: their own at any time, another's once the scores are open.

    Raises:
        HTTPException: 404, or 403 with one message whether or not anything has been scored.
    """
    comparison = edits.comparison_or_404(db, project_id, comparison_id)
    evaluator = evaluators.evaluator_or_404(db, comparison.id, evaluator_id)
    reader = evaluators.reader_of(db, current_user, project_or_404(db, project_id), comparison)
    if evaluator.id not in {e.id for e in reader.own} and not reader.reads_individual:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "An evaluator's scores can be read by the evaluator, and once they are open by moderators, editors and other evaluators.",
        )
    return evaluator, reader


@router.get(f"{_EVALUATOR}/scores", response_model=EvaluatorScoresPage)
def get_evaluator_scores(
    project_id: UUID, comparison_id: UUID, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
    found: tuple[ComparisonEvaluator, evaluators.Reader] = Depends(readable_evaluator), current_user: User = Depends(require_view),
    db: Session = Depends(get_db),
):
    """A page of options as one evaluator scored them, for the criteria assigned to them."""
    evaluator, reader = found
    comparison = edits.comparison_or_404(db, project_id, comparison_id)
    return evaluation_reading.evaluator_scores(
        db, project_or_404(db, project_id), comparison, evaluator, reader, current_user, limit=limit, offset=offset,
    )


@router.put(f"{_EVALUATOR}/scores", response_model=PartsChanged)
def update_evaluator_scores(payload: ScoresUpdate, own: tuple[Work, ComparisonEvaluator] = Depends(own_evaluator)):
    """Writes the evaluator's own scores of up to 1,000 cells. Every other cell, and every field left out, is kept."""
    work, evaluator = own
    scoring.write_scores(work, payload.scores, evaluator)
    return changed(work)


@router.get(f"{_EVALUATOR}/criteria/{{criterion_id}}/judgements", response_model=JudgementsOut)
def list_evaluator_judgements(
    project_id: UUID, comparison_id: UUID, criterion_id: UUID,
    found: tuple[ComparisonEvaluator, evaluators.Reader] = Depends(readable_evaluator), db: Session = Depends(get_db),
):
    """One evaluator's pairwise answers under a criterion, and the scores they give."""
    evaluator, reader = found
    comparison = edits.comparison_or_404(db, project_id, comparison_id)
    return reading.judgements_out(
        db, comparison, criterion_in_pairs(db, comparison.id, criterion_id), evaluator=evaluator,
        readable=reader.readable(ComparisonOptionJudgement),
    )


@router.put(f"{_EVALUATOR}/criteria/{{criterion_id}}/judgements", response_model=JudgementsSaved)
def update_evaluator_judgements(
    criterion_id: UUID, payload: JudgementsUpdate, own: tuple[Work, ComparisonEvaluator] = Depends(own_evaluator),
):
    """Adds, changes or withdraws the evaluator's own pairwise answers. Every answer not named is kept."""
    work, evaluator = own
    replaced = scoring.write_option_judgements(
        work, criterion_in_pairs(work.db, work.comparison.id, criterion_id), payload, evaluator,
    )
    return JudgementsSaved(replaced_proposals=replaced, **changed(work).model_dump())


@router.post(f"{_EVALUATOR}/submit", response_model=PartsChanged)
def submit_scores(own: tuple[Work, ComparisonEvaluator] = Depends(own_evaluator)):
    """Submits the evaluator's scores, which locks them. 422 while an assigned score is missing, with the criteria named."""
    evaluators.submit(*own)
    return changed(own[0])


@router.post(f"{_EVALUATOR}/withdraw-submission", response_model=PartsChanged)
def withdraw_submission(own: tuple[Work, ComparisonEvaluator] = Depends(own_evaluator)):
    """Takes the evaluator's submission back until the scores are opened."""
    evaluators.withdraw_submission(*own)
    return changed(own[0])


# --- moderation -------------------------------------------------------------------------------------------------------


@router.post("/scoring/open", response_model=PartsChanged)
def open_scores(payload: ScoringOpen, work: Work = Depends(_moderating)):
    """Opens the evaluators' scores. 422 without a reason while an evaluator has not submitted, naming who is outstanding.
    What they entered without submitting is read and counted."""
    edits.check_version(work.comparison, payload.row_version)
    evaluators.open_scores(work, payload.reason)
    return changed(work)


@router.post("/scoring/reopen", response_model=PartsChanged)
def reopen_scores(payload: ScoringReopen, work: Work = Depends(_moderating)):
    """Seals the scores again with a reason, so the evaluators can change them. The comparison is marked as rescored after opening."""
    edits.check_version(work.comparison, payload.row_version)
    evaluators.reopen_scores(work, payload.reason, payload.evaluator_ids)
    return changed(work)


@router.get("/moderation", response_model=ModerationPage)
def get_moderation(
    project_id: UUID, comparison_id: UUID, show: evaluation_reading.ModerationShow = "all", limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0), current_user: User = Depends(require_view), db: Session = Depends(get_db),
):
    """A page of cells with the mean and spread of the evaluators' scores and the agreed one. Moderators, editors and evaluators
    also read each score with its rationale. 409 while the scores are sealed."""
    comparison = edits.comparison_or_404(db, project_id, comparison_id)
    project = project_or_404(db, project_id)
    return evaluation_reading.moderation_page(
        db, project, comparison, evaluators.reader_of(db, current_user, project, comparison), current_user, show=show, limit=limit,
        offset=offset,
    )
