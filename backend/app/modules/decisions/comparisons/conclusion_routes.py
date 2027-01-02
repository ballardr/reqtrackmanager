"""
Module: modules.decisions.comparisons.conclusion_routes

The project API of a comparison's conclusion and of its versions, all below `/comparisons/{comparison_id}`. Approving, returning
and reopening are in `project_routes`.

Responsibilities:
- `/recommended-options`, `/conclusion-check`, `/conclude`: what is recommended, what the person should know, and concluding.
- `/decision`: a draft Decision from the conclusion.
- `/versions`: what each conclusion said, with its options and pairwise answers.

Design decisions:
- Reading needs what reading the comparison needs. Recommending and concluding need the right to edit it. Creating a Decision
  needs what creating any Decision does.
- Concluding answers with the warnings it was stored with, so a client that did not ask for the check is still told.

Dependencies: `conclusion`, `decision_drafts`, `version_reading`.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.modules.decisions.comparisons import conclusion, decision_drafts, edits, evaluators, service, version_reading
from app.modules.decisions.comparisons.part_routes import changed, editing, locked
from app.modules.decisions.comparisons.part_schemas import JudgementsOut, PartsChanged
from app.modules.decisions.comparisons.parts import Work
from app.modules.decisions.comparisons.project_routes import comparisons_out, require_view
from app.modules.decisions.comparisons.reading import OptionOrder
from app.modules.decisions.comparisons.references import Names
from app.modules.decisions.comparisons.version_schemas import (
    ComparisonConclude,
    ComparisonConcluded,
    ConclusionCheck,
    DecisionCreated,
    DecisionFromComparison,
    RecommendationUpdate,
    VersionOptionsPage,
    VersionOut,
    VersionsPage,
)
from app.services.lookups import project_or_404

router = APIRouter(prefix="/comparisons/{comparison_id}", tags=["decisions-comparisons"])

_VERSION = "/versions/{version_number}"


# --- concluding -------------------------------------------------------------------------------------------------------


@router.put("/recommended-options", response_model=PartsChanged)
def update_recommended_options(payload: RecommendationUpdate, work: Work = Depends(editing)):
    """Sets the recommended options, none, one or several, and why they are not the highest ranked where they are not."""
    edits.check_version(work.comparison, payload.row_version)
    conclusion.recommend(work, payload.option_ids, payload.reason, states_reason="reason" in payload.model_fields_set)
    return changed(work)


@router.get("/conclusion-check", response_model=ConclusionCheck)
def check_conclusion(
    project_id: UUID, comparison_id: UUID, _: User = Depends(require_view), db: Session = Depends(get_db),
):
    """Whether the recommended options need a reason, and what is incomplete, out of date, unconfirmed or not agreed. None of it
    stops a conclusion or an approval except a missing reason and `enforced_gaps`."""
    return conclusion.check(db, project_or_404(db, project_id), edits.comparison_or_404(db, project_id, comparison_id))


@router.post("/conclude", response_model=ComparisonConcluded)
def conclude_comparison(payload: ComparisonConclude, work: Work = Depends(locked)):
    """Moves a comparison in progress to Concluded, locks its content and stores it as a numbered version. Its owner or a
    Comparison Lead may. 422 when the recommended options are not the highest ranked and no reason is given; 409 while
    independent scores are sealed, or a criterion that the comparison's type enforces is missing or differs. Anything incomplete is
    a warning in the answer."""
    db, comparison = work.db, work.comparison
    service.require_edit(db, work.actor, work.project, comparison)
    edits.check_version(comparison, payload.row_version)
    try:
        number, warnings = conclusion.conclude(work, payload)
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    db.flush()
    out = ComparisonConcluded(
        **comparisons_out(db, comparison.project_id, [comparison])[0].model_dump(), version_number=number, warnings=warnings,
    )
    db.commit()
    return out


@router.post("/decision", response_model=DecisionCreated, status_code=status.HTTP_201_CREATED)
def create_decision_from_comparison(payload: DecisionFromComparison, work: Work = Depends(locked)):
    """Creates a draft Decision from a concluded or approved comparison, with the question, the options considered, the
    recommended options and the reasons as its text, and links the two. The Decision is not updated afterwards."""
    out = decision_drafts.draft_decision(work, payload)
    work.db.commit()
    return out


# --- versions ---------------------------------------------------------------------------------------------------------


@router.get("/versions", response_model=VersionsPage)
def list_versions(
    project_id: UUID, comparison_id: UUID, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
    _: User = Depends(require_view), db: Session = Depends(get_db),
):
    """The comparison's conclusions, the latest first, each with its approval and why it ended."""
    return version_reading.versions_page(db, edits.comparison_or_404(db, project_id, comparison_id), limit=limit, offset=offset)


@router.get(_VERSION, response_model=VersionOut)
def get_version(
    project_id: UUID, comparison_id: UUID, version_number: int, current_user: User = Depends(require_view),
    db: Session = Depends(get_db),
):
    """What one conclusion said: the question, settings, criteria, result, evaluators, recommendation and warnings."""
    comparison, project = edits.comparison_or_404(db, project_id, comparison_id), project_or_404(db, project_id)
    return version_reading.version_out(
        db, comparison, version_reading.version_or_404(db, comparison, version_number, with_content=True),
        Names(db, project, current_user.id), evaluators.reader_of(db, current_user, project, comparison),
    )


@router.get(f"{_VERSION}/options", response_model=VersionOptionsPage)
def list_version_options(
    project_id: UUID, comparison_id: UUID, version_number: int, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
    order: OptionOrder = "position", current_user: User = Depends(require_view), db: Session = Depends(get_db),
):
    """A page of a version's options with their scores, rationale and evidence. Each evaluator's scores are included for those
    who may read the comparison's own."""
    comparison, project = edits.comparison_or_404(db, project_id, comparison_id), project_or_404(db, project_id)
    return version_reading.version_options(
        db, version_reading.version_or_404(db, comparison, version_number, with_content=True), Names(db, project, current_user.id),
        evaluators.reader_of(db, current_user, project, comparison), limit=limit, offset=offset, order=order,
    )


@router.get(f"{_VERSION}/judgements", response_model=JudgementsOut)
def get_version_judgements(
    project_id: UUID, comparison_id: UUID, version_number: int,
    criterion_id: UUID | None = Query(None, description="The criterion the options were compared under; left out for the weights."),
    evaluator_id: UUID | None = Query(None, description="Whose answers; left out for the agreed ones."),
    current_user: User = Depends(require_view), db: Session = Depends(get_db),
):
    """One set of a version's pairwise answers. 404 when it holds none."""
    comparison, project = edits.comparison_or_404(db, project_id, comparison_id), project_or_404(db, project_id)
    return version_reading.version_judgements(
        db, version_reading.version_or_404(db, comparison, version_number, with_content=True), Names(db, project, current_user.id),
        evaluators.reader_of(db, current_user, project, comparison), criterion_id=criterion_id, evaluator_id=evaluator_id,
    )
