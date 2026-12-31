"""
Module: modules.decisions.comparisons.part_routes

The project API of the parts of an options comparison, all below `/comparisons/{comparison_id}`.

Responsibilities:
- `/scoring`: the scale and the weighting method.
- `/criteria`, `/weights`, `/weight-judgements`: evaluation criteria and their weights.
- `/options`: options, adding many from records, their order and their files.
- `/scores`, `/criteria/{id}/judgements`: agreed scores and pairwise answers, and confirming those marked for reassessment.
- `/ranking`: the result and its sensitivity.

Design decisions:
- Reading needs what reading the comparison needs. Every write needs the right to edit the comparison, locks its row, and is
  refused once it is concluded; only confirming that a score still stands is allowed then.
- One transaction per request: a refused cell, record or link rule leaves nothing behind.

Dependencies: `parts` and `scoring` (writes), `reading` (responses), `attachments`.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_request_channel
from app.models.user import User
from app.modules.decisions.comparisons import attachments, edits, matrix, parts, reading, scoring, service
from app.modules.decisions.comparisons.models import ComparisonCriterion, ComparisonOption
from app.modules.decisions.comparisons.part_schemas import (
    CriteriaOut,
    CriterionCreate,
    CriterionSaved,
    CriterionUpdate,
    JudgementsOut,
    JudgementsUpdate,
    OptionCreate,
    OptionsAdded,
    OptionSaved,
    OptionsFromRecords,
    OptionsPage,
    OptionUpdate,
    PartOrder,
    PartsChanged,
    RankingOut,
    ScoreGrid,
    ScoresConfirm,
    ScoresConfirmed,
    ScoresUpdate,
    ScoringUpdate,
    WeightsUpdate,
)
from app.modules.decisions.comparisons.project_routes import require_view
from app.schemas.file import FileAssetOut
from app.services.lookups import project_or_404

router = APIRouter(prefix="/comparisons/{comparison_id}", tags=["decisions-comparisons"])

_CRITERION = "/criteria/{criterion_id}"
_OPTION = "/options/{option_id}"


def _work(
    project_id: UUID, comparison_id: UUID, user: User = Depends(require_view), db: Session = Depends(get_db),
    channel: str = Depends(get_request_channel),
) -> parts.Work:
    """The caller's change to the comparison: found, locked for this request, editable by them and still being worked on.

    Raises:
        HTTPException: 404, 403 or 409 respectively.
    """
    work = _confirming(project_id, comparison_id, user, db, channel)
    edits.require_unlocked(work.comparison)
    return work


def _confirming(
    project_id: UUID, comparison_id: UUID, user: User = Depends(require_view), db: Session = Depends(get_db),
    channel: str = Depends(get_request_channel),
) -> parts.Work:
    """As `_work`, for a request that changes no content and so is allowed after the comparison is concluded."""
    project = project_or_404(db, project_id)
    comparison = edits.comparison_or_404(db, project_id, comparison_id, lock=True)
    service.require_edit(db, user, project, comparison)
    return parts.Work(db, project, comparison, user, via_ai=channel == "mcp")


def _changed(work: parts.Work) -> PartsChanged:
    """Commits and answers with the comparison's new version."""
    out = PartsChanged(row_version=work.comparison.row_version, notices=work.notices)
    work.db.commit()
    return out


# --- settings and criteria --------------------------------------------------------------------------------------------


@router.put("/scoring", response_model=PartsChanged)
def update_scoring(payload: ScoringUpdate, work: parts.Work = Depends(_work)):
    """Changes the scale and the weighting method. 422 for a scale that leaves a score outside it, with the scores named."""
    edits.check_version(work.comparison, payload.row_version)
    parts.update_scoring(work, payload)
    return _changed(work)


@router.get("/criteria", response_model=CriteriaOut)
def list_criteria(
    project_id: UUID, comparison_id: UUID, current_user: User = Depends(require_view), db: Session = Depends(get_db),
):
    """The evaluation criteria in order, with each weight as a percentage of the total and the records it comes from."""
    comparison = edits.comparison_or_404(db, project_id, comparison_id)
    return reading.criteria_out(db, project_or_404(db, project_id), comparison, current_user)


@router.post("/criteria", response_model=CriterionSaved, status_code=status.HTTP_201_CREATED)
def add_criterion(payload: CriterionCreate, work: parts.Work = Depends(_work)):
    """Adds an evaluation criterion, on its own or from one or more records."""
    criterion_id = parts.add_criterion(work, payload).id
    return CriterionSaved(criterion_id=criterion_id, **_changed(work).model_dump())


@router.put("/criteria/order", response_model=PartsChanged)
def order_criteria(payload: PartOrder, work: parts.Work = Depends(_work)):
    """Sets the order the criteria are listed in. It does not change their weights."""
    edits.check_version(work.comparison, payload.row_version)
    parts.reorder(work, ComparisonCriterion, payload.ids)
    return _changed(work)


@router.put(_CRITERION, response_model=PartsChanged)
def update_criterion(criterion_id: UUID, payload: CriterionUpdate, work: parts.Work = Depends(_work)):
    """Edits a criterion. 409 when a new kind or scoring method cannot keep its scores and `discard_scores` is not set."""
    parts.update_criterion(work, parts.criterion_or_404(work.db, work.comparison.id, criterion_id), payload)
    return _changed(work)


@router.delete(_CRITERION, response_model=PartsChanged)
def remove_criterion(criterion_id: UUID, work: parts.Work = Depends(_work)):
    """Deletes a criterion with its scores."""
    parts.remove_criterion(work, parts.criterion_or_404(work.db, work.comparison.id, criterion_id))
    return _changed(work)


@router.put("/weights", response_model=PartsChanged)
def update_weights(payload: WeightsUpdate, work: parts.Work = Depends(_work)):
    """Sets the weights of a direct weighting, or the order of importance of a ranked one."""
    edits.check_version(work.comparison, payload.row_version)
    parts.update_weights(work, payload)
    return _changed(work)


@router.get("/weight-judgements", response_model=JudgementsOut)
def list_weight_judgements(
    project_id: UUID, comparison_id: UUID, _: User = Depends(require_view), db: Session = Depends(get_db),
):
    """The pairwise answers about which criterion matters more, and the weights they give."""
    return reading.judgements_out(db, edits.comparison_or_404(db, project_id, comparison_id), None)


@router.put("/weight-judgements", response_model=PartsChanged)
def update_weight_judgements(payload: JudgementsUpdate, work: parts.Work = Depends(_work)):
    """Adds, changes or withdraws answers about the criteria. Every answer not named is kept."""
    scoring.write_weight_judgements(work, payload)
    return _changed(work)


# --- options ----------------------------------------------------------------------------------------------------------


@router.get("/options", response_model=OptionsPage)
def list_options(
    project_id: UUID, comparison_id: UUID, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
    order: reading.OptionOrder = "position", search: str | None = Query(None, max_length=500),
    current_user: User = Depends(require_view), db: Session = Depends(get_db),
):
    """A page of options with their scores, rationale and evidence. Totals and ranks count every option of the comparison."""
    comparison = edits.comparison_or_404(db, project_id, comparison_id)
    return reading.options_page(
        db, project_or_404(db, project_id), comparison, current_user, limit=limit, offset=offset, order=order, search=search,
    )


@router.post("/options", response_model=OptionSaved, status_code=status.HTTP_201_CREATED)
def add_option(payload: OptionCreate, work: parts.Work = Depends(_work)):
    """Adds an option: anything that could be chosen, which may name a record."""
    option_id = parts.add_option(work, payload).id
    return OptionSaved(option_id=option_id, **_changed(work).model_dump())


@router.post("/options/from-records", response_model=OptionsAdded, status_code=status.HTTP_201_CREATED)
def add_options_from_records(payload: OptionsFromRecords, work: parts.Work = Depends(_work)):
    """Adds one option for each record, named by its code and title. A record that is an option already is left out."""
    added, present = parts.add_options_from_records(work, payload)
    ids = [option.id for option in added]
    return OptionsAdded(option_ids=ids, already_present=present, **_changed(work).model_dump())


@router.put("/options/order", response_model=PartsChanged)
def order_options(payload: PartOrder, work: parts.Work = Depends(_work)):
    """Sets the order the options are listed in."""
    edits.check_version(work.comparison, payload.row_version)
    parts.reorder(work, ComparisonOption, payload.ids)
    return _changed(work)


@router.put(_OPTION, response_model=PartsChanged)
def update_option(option_id: UUID, payload: OptionUpdate, work: parts.Work = Depends(_work)):
    """Edits an option."""
    parts.update_option(work, parts.option_or_404(work.db, work.comparison.id, option_id), payload)
    return _changed(work)


@router.delete(_OPTION, response_model=PartsChanged)
def remove_option(option_id: UUID, work: parts.Work = Depends(_work)):
    """Deletes an option with its scores and files."""
    parts.remove_option(work, parts.option_or_404(work.db, work.comparison.id, option_id))
    return _changed(work)


@router.get(f"{_OPTION}/files", response_model=list[FileAssetOut])
def list_option_files(
    project_id: UUID, comparison_id: UUID, option_id: UUID, _: User = Depends(require_view), db: Session = Depends(get_db),
):
    """The files attached to an option."""
    comparison = edits.comparison_or_404(db, project_id, comparison_id)
    return attachments.files_of(db, comparison, parts.option_or_404(db, comparison.id, option_id))


@router.post(f"{_OPTION}/files", response_model=FileAssetOut, status_code=status.HTTP_201_CREATED)
async def upload_option_file(
    project_id: UUID, comparison_id: UUID, option_id: UUID, file: UploadFile = File(...),
    current_user: User = Depends(require_view), db: Session = Depends(get_db),
):
    """Attaches a file to an option, such as a quotation. Everyone who can read the comparison can read it."""
    project = project_or_404(db, project_id)
    service.require_edit(db, current_user, project, edits.comparison_or_404(db, project_id, comparison_id))
    # The body is read before the row is locked, so a slow upload does not hold up other people's changes.
    data = await file.read()
    comparison = edits.comparison_or_404(db, project_id, comparison_id, lock=True)
    edits.require_unlocked(comparison)
    asset = attachments.attach(
        db, project, comparison, current_user, option=parts.option_or_404(db, comparison.id, option_id),
        filename=file.filename, content_type=file.content_type, data=data,
    )
    db.commit()
    db.refresh(asset)
    return asset


@router.delete(f"{_OPTION}/files/{{file_id}}", status_code=status.HTTP_204_NO_CONTENT)
def remove_option_file(option_id: UUID, file_id: UUID, work: parts.Work = Depends(_work)):
    """Removes a file from an option."""
    option = parts.option_or_404(work.db, work.comparison.id, option_id)
    attachments.detach(work.db, work.comparison, work.actor, file_id, option=option)
    work.db.commit()


# --- scores and result ------------------------------------------------------------------------------------------------


@router.get("/scores", response_model=ScoreGrid)
def get_scores(project_id: UUID, comparison_id: UUID, _: User = Depends(require_view), db: Session = Depends(get_db)):
    """Every score without its text, for recalculating the result while weights are edited."""
    return reading.score_grid(db, edits.comparison_or_404(db, project_id, comparison_id))


@router.put("/scores", response_model=PartsChanged)
def update_scores(payload: ScoresUpdate, work: parts.Work = Depends(_work)):
    """Writes the agreed scores of up to 1,000 cells. Every other cell, and every field left out, is kept."""
    scoring.write_scores(work, payload.scores)
    return _changed(work)


@router.post("/scores/confirm", response_model=ScoresConfirmed)
def confirm_scores(payload: ScoresConfirm, work: parts.Work = Depends(_confirming)):
    """Confirms that scores marked for reassessment still stand. It is also allowed when the comparison is concluded or
    approved, because it changes no content."""
    confirmed = scoring.confirm(work, payload.cells)
    return ScoresConfirmed(confirmed=confirmed, **_changed(work).model_dump())


def _criterion_in_pairs(db: Session, comparison_id: UUID, criterion_id: UUID) -> ComparisonCriterion:
    criterion = parts.criterion_or_404(db, comparison_id, criterion_id)
    if not matrix.scored_in_pairs(criterion):
        raise HTTPException(status.HTTP_409_CONFLICT, "The options are not compared in pairs under this criterion.")
    return criterion


@router.get(f"{_CRITERION}/judgements", response_model=JudgementsOut)
def list_option_judgements(
    project_id: UUID, comparison_id: UUID, criterion_id: UUID, _: User = Depends(require_view), db: Session = Depends(get_db),
):
    """The pairwise answers about which option is better under a criterion, and the scores they give."""
    comparison = edits.comparison_or_404(db, project_id, comparison_id)
    return reading.judgements_out(db, comparison, _criterion_in_pairs(db, comparison.id, criterion_id))


@router.put(f"{_CRITERION}/judgements", response_model=PartsChanged)
def update_option_judgements(criterion_id: UUID, payload: JudgementsUpdate, work: parts.Work = Depends(_work)):
    """Adds, changes or withdraws answers about the options. Every answer not named is kept."""
    scoring.write_option_judgements(work, _criterion_in_pairs(work.db, work.comparison.id, criterion_id), payload)
    return _changed(work)


@router.get("/ranking", response_model=RankingOut)
def get_ranking(project_id: UUID, comparison_id: UUID, _: User = Depends(require_view), db: Session = Depends(get_db)):
    """The result: each option's total, rank and state, and how far each weight can move before the result changes."""
    return reading.ranking_out(db, edits.comparison_or_404(db, project_id, comparison_id))
