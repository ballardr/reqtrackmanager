"""
Module: modules.decisions.comparisons.judging_routes

The project API of AI-assisted judging, below `/comparisons/{comparison_id}`: the next question to put to a person, and what an
AI client proposed.

Responsibilities:
- `.../question`: the next pair to judge, about the criteria, the options or an evaluator's own answers. The answer is recorded
  through the address the question is below.
- `/proposals`, `/evaluators/{id}/proposals`: the values nobody has confirmed, and confirming and discarding them.

Design decisions:
- A question needs the right to read the comparison, which shows the answers it is chosen from; recording the answer needs more.
- Everyone who reads the comparison reads the shared proposals. An evaluator's own are read by whoever may read their scores.
- Confirming is refused for an AI client, whoever its token belongs to.

Dependencies: `judging`, `proposals`, `part_routes` and `evaluation_routes` (the locked requests).
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.modules.decisions.comparisons import edits, evaluators, judging, proposals
from app.modules.decisions.comparisons.evaluation_routes import own_evaluator, readable_evaluator
from app.modules.decisions.comparisons.models import ComparisonEvaluator, ComparisonOptionJudgement, ComparisonScore
from app.modules.decisions.comparisons.part_routes import changed, criterion_in_pairs, locked
from app.modules.decisions.comparisons.part_schemas import JudgingQuestion, ProposalsChosen, ProposalsPage, ProposalsResolved
from app.modules.decisions.comparisons.parts import Work
from app.modules.decisions.comparisons.project_routes import require_view
from app.services.lookups import project_or_404

router = APIRouter(prefix="/comparisons/{comparison_id}", tags=["decisions-comparisons"])

_EVALUATOR = "/evaluators/{evaluator_id}"


# --- questions --------------------------------------------------------------------------------------------------------


@router.get("/weight-judgements/question", response_model=JudgingQuestion)
def next_weight_question(project_id: UUID, comparison_id: UUID, _: User = Depends(require_view), db: Session = Depends(get_db)):
    """The next two criteria a person should compare. Pairs only an AI client has judged are still asked. Record the answer with
    `PUT .../weight-judgements`."""
    return judging.weight_question(db, edits.comparison_or_404(db, project_id, comparison_id))


@router.get("/criteria/{criterion_id}/judgements/question", response_model=JudgingQuestion)
def next_option_question(
    project_id: UUID, comparison_id: UUID, criterion_id: UUID, _: User = Depends(require_view), db: Session = Depends(get_db),
):
    """The next two options a person should compare under a criterion. 409 while evaluators' scores are withheld, because no agreed
    answer can be recorded."""
    comparison = edits.comparison_or_404(db, project_id, comparison_id)
    return judging.option_question(db, comparison, criterion_in_pairs(db, comparison.id, criterion_id))


@router.get(f"{_EVALUATOR}/criteria/{{criterion_id}}/judgements/question", response_model=JudgingQuestion)
def next_evaluator_question(
    project_id: UUID, comparison_id: UUID, evaluator_id: UUID, criterion_id: UUID, current_user: User = Depends(require_view),
    db: Session = Depends(get_db),
):
    """The next two options an evaluator should compare. Only the evaluator, or a member of the group that is one, is asked."""
    comparison = edits.comparison_or_404(db, project_id, comparison_id)
    evaluator = evaluators.evaluator_or_404(db, comparison.id, evaluator_id)
    evaluators.require_own(db, current_user, project_or_404(db, project_id), comparison, evaluator)
    return judging.option_question(db, comparison, criterion_in_pairs(db, comparison.id, criterion_id), evaluator)


# --- proposals --------------------------------------------------------------------------------------------------------


def _settling(work: Work = Depends(locked)) -> Work:
    """A change to a comparison that is still being worked on. What the person may settle is for `proposals.settleable`.

    Raises:
        HTTPException: 404 or 409.
    """
    edits.require_unlocked(work.comparison)
    return work


def _resolved(work: Work, counts: tuple[int, int]) -> ProposalsResolved:
    resolved, remaining = counts
    return ProposalsResolved(resolved=resolved, remaining=remaining, **changed(work).model_dump())


@router.get("/proposals", response_model=ProposalsPage)
def list_proposals(
    project_id: UUID, comparison_id: UUID, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
    current_user: User = Depends(require_view), db: Session = Depends(get_db),
):
    """The scores, pairwise answers, weights and mandatory criteria that an AI client proposed and nobody has confirmed. Those made
    for an evaluator are in the evaluator's own list."""
    comparison = edits.comparison_or_404(db, project_id, comparison_id)
    return proposals.page(
        db, project_or_404(db, project_id), comparison, proposals.shared(comparison), current_user, limit=limit, offset=offset,
    )


@router.post("/proposals/confirm", response_model=ProposalsResolved)
def confirm_proposals(payload: ProposalsChosen, work: Work = Depends(_settling)):
    """Confirms proposals as the person's own judgement, all of them or those named. 403 for an AI client."""
    return _resolved(work, proposals.confirm(work, proposals.settleable(work), payload))


@router.post("/proposals/discard", response_model=ProposalsResolved)
def discard_proposals(payload: ProposalsChosen, work: Work = Depends(_settling)):
    """Deletes proposed scores and pairwise answers, all of them or those named. The importance of a criterion is kept."""
    return _resolved(work, proposals.discard(work, proposals.settleable(work), payload))


@router.get(f"{_EVALUATOR}/proposals", response_model=ProposalsPage)
def list_evaluator_proposals(
    project_id: UUID, comparison_id: UUID, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
    found: tuple[ComparisonEvaluator, evaluators.Reader] = Depends(readable_evaluator), current_user: User = Depends(require_view),
    db: Session = Depends(get_db),
):
    """What an AI client proposed for an evaluator. None of it counts until the evaluator confirms it."""
    evaluator, reader = found
    comparison = edits.comparison_or_404(db, project_id, comparison_id)
    readable = {table: reader.readable(table) for table in (ComparisonScore, ComparisonOptionJudgement)}
    return proposals.page(
        db, project_or_404(db, project_id), comparison, proposals.own(comparison, evaluator, readable), current_user, limit=limit,
        offset=offset,
    )


@router.post(f"{_EVALUATOR}/proposals/confirm", response_model=ProposalsResolved)
def confirm_evaluator_proposals(payload: ProposalsChosen, own: tuple[Work, ComparisonEvaluator] = Depends(own_evaluator)):
    """Confirms proposals as the evaluator's own scores. 403 for an AI client; 409 once the scores are submitted or open."""
    work, evaluator = own
    evaluators.require_scoring(evaluator, work.comparison)
    return _resolved(work, proposals.confirm(work, proposals.own(work.comparison, evaluator), payload, evaluator))


@router.post(f"{_EVALUATOR}/proposals/discard", response_model=ProposalsResolved)
def discard_evaluator_proposals(payload: ProposalsChosen, own: tuple[Work, ComparisonEvaluator] = Depends(own_evaluator)):
    """Deletes what an AI client proposed for the evaluator, all of it or the values named."""
    work, evaluator = own
    evaluators.require_scoring(evaluator, work.comparison)
    return _resolved(work, proposals.discard(work, proposals.own(work.comparison, evaluator), payload, evaluator))
