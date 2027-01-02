"""
Module: modules.decisions.comparisons.part_routes

The project API of the parts of an options comparison that everyone who edits it shares, all below
`/comparisons/{comparison_id}`. Independent scoring is in `evaluation_routes`, and judging questions and proposals in
`judging_routes`.

Responsibilities:
- `/scoring`: the scale, the weighting method, the scoring mode and the spread threshold.
- `/criteria`, `/weights`, `/weight-judgements`: evaluation criteria and their weights.
- `/options`: options, adding many from records, their order and their files.
- `/scores`, `/criteria/{id}/judgements`: agreed scores and pairwise answers, and confirming those marked for reassessment.
- `/ranking`: the result and its sensitivity.

Design decisions:
- Reading needs what reading the comparison needs. Every write needs the right to edit the comparison, locks its row, and is
  refused once it is concluded; only confirming that a score still stands is allowed then.
- Recording an agreed score from evaluators' scores needs the right to moderate instead of the right to edit.
- One transaction per request: a refused cell, record or link rule leaves nothing behind.

Dependencies: `parts` and `scoring` (writes), `reading` (responses), `attachments`.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_request_channel
from app.models.assessment import ScoringMode
from app.models.user import User
from app.modules.decisions.comparisons import attachments, edits, matrix, parts, reading, scoring, service, template_use
from app.modules.decisions.comparisons.models import ComparisonCriterion, ComparisonOption
from app.modules.decisions.comparisons.part_schemas import (
    CriteriaOut,
    CriterionCreate,
    CriterionSaved,
    CriterionUpdate,
    EnforcedApplied,
    EnforcedApply,
    JudgementsOut,
    JudgementsSaved,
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
    TemplateApplied,
    WeightsUpdate,
)
from app.modules.decisions.comparisons.project_routes import require_view
from app.modules.decisions.comparisons.references import Names
from app.modules.decisions.comparisons.schemas import ComparisonMove
from app.schemas.file import FileAssetOut
from app.services.lookups import project_or_404

router = APIRouter(prefix="/comparisons/{comparison_id}", tags=["decisions-comparisons"])

_CRITERION = "/criteria/{criterion_id}"
_OPTION = "/options/{option_id}"


def locked(
    project_id: UUID, comparison_id: UUID, user: User = Depends(require_view), db: Session = Depends(get_db),
    channel: str = Depends(get_request_channel),
) -> parts.Work:
    """A reader's request on the comparison, whose row is locked for it. The caller of this checks what the reader may do.

    Raises:
        HTTPException: 404.
    """
    project = project_or_404(db, project_id)
    return parts.Work(db, project, edits.comparison_or_404(db, project_id, comparison_id, lock=True), user, via_ai=channel == "mcp")


def editing(work: parts.Work = Depends(locked)) -> parts.Work:
    """The caller's change to the comparison: found, locked for this request, editable by them and still being worked on.

    Raises:
        HTTPException: 404, 403 or 409 respectively.
    """
    service.require_edit(work.db, work.actor, work.project, work.comparison)
    edits.require_unlocked(work.comparison)
    return work


def confirming(work: parts.Work = Depends(locked)) -> parts.Work:
    """A request of whoever may edit the comparison, or moderate one that is scored independently. What is asked for decides which of
    the two it takes (`scoring.require_rights`). It is allowed after the comparison is concluded, for a request that changes no
    content.

    Raises:
        HTTPException: 404 or 403.
    """
    if not service.may_edit(work.db, work.actor, work.project, work.comparison):
        if work.comparison.scoring_mode is ScoringMode.INDEPENDENT:
            service.require_moderate(work.db, work.actor, work.project, work.comparison)
        else:
            service.require_edit(work.db, work.actor, work.project, work.comparison)
    return work


def giving(work: parts.Work = Depends(confirming)) -> parts.Work:
    """As `confirming`, for a change of content.

    Raises:
        HTTPException: 404, 403 or 409 as `editing`.
    """
    edits.require_unlocked(work.comparison)
    return work


def agreeing(work: parts.Work = Depends(giving)) -> parts.Work:
    """A change of agreed answers about the options: by whoever may edit the comparison, or may moderate one that is scored independently.

    Raises:
        HTTPException: 404, 403 or 409 as `editing`.
    """
    if work.comparison.scoring_mode is ScoringMode.INDEPENDENT:
        service.require_moderate(work.db, work.actor, work.project, work.comparison)
    return work


def changed(work: parts.Work) -> PartsChanged:
    """Commits and answers with the comparison's new version."""
    out = PartsChanged(row_version=work.comparison.row_version, notices=work.notices)
    work.db.commit()
    return out


# --- settings and criteria --------------------------------------------------------------------------------------------


@router.put("/scoring", response_model=PartsChanged)
def update_scoring(payload: ScoringUpdate, work: parts.Work = Depends(editing)):
    """Changes the scale, the weighting method, the scoring mode and the spread threshold. 422 for a scale that leaves a score
    outside it. 409 for a change to independent scoring that would withhold scores and is not confirmed, and for a change to
    direct scoring while evaluators' scores are sealed."""
    edits.check_version(work.comparison, payload.row_version)
    parts.update_scoring(work, payload)
    return changed(work)


@router.post("/apply-template", response_model=TemplateApplied)
def apply_template(payload: ComparisonMove, work: parts.Work = Depends(editing)):
    """Gives a comparison without criteria, or with only those its type enforces and no values, the scoring settings and criteria of its
    type's template. Its owner or a Comparison Lead may. 409 when it has others, its type has no template, or `row_version` is out of
    date."""
    edits.check_version(work.comparison, payload.row_version)
    added = template_use.apply_to(work)
    return TemplateApplied(criteria_added=added, **changed(work).model_dump())


@router.post("/apply-enforced-criteria", response_model=EnforcedApplied)
def apply_enforced_criteria(payload: EnforcedApply, work: parts.Work = Depends(editing)):
    """Adds the criteria that the comparison's type enforces and the comparison lacks, and changes those that differ to what is
    enforced. Its owner or a Comparison Lead may. 409 when a criterion cannot keep its values and `discard_scores` is not set, or
    its scale changes and `existing_scores` is not set."""
    edits.check_version(work.comparison, payload.row_version)
    added, updated = template_use.apply_enforced(work, discard_scores=payload.discard_scores, existing_scores=payload.existing_scores)
    return EnforcedApplied(criteria_added=added, criteria_changed=updated, **changed(work).model_dump())


@router.get("/criteria", response_model=CriteriaOut)
def list_criteria(
    project_id: UUID, comparison_id: UUID, current_user: User = Depends(require_view), db: Session = Depends(get_db),
):
    """The evaluation criteria in order, with what each holds, its weight as a percentage of the total and the records it comes from."""
    comparison = edits.comparison_or_404(db, project_id, comparison_id)
    project = project_or_404(db, project_id)
    return reading.criteria_out(db, project, comparison, Names(db, project, current_user.id))


@router.post("/criteria", response_model=CriterionSaved, status_code=status.HTTP_201_CREATED)
def add_criterion(payload: CriterionCreate, work: parts.Work = Depends(editing)):
    """Adds an evaluation criterion, on its own or from one or more records."""
    criterion_id = parts.add_criterion(work, payload).id
    return CriterionSaved(criterion_id=criterion_id, **changed(work).model_dump())


@router.put("/criteria/order", response_model=PartsChanged)
def order_criteria(payload: PartOrder, work: parts.Work = Depends(editing)):
    """Sets the order the criteria are listed in. It does not change their weights."""
    edits.check_version(work.comparison, payload.row_version)
    parts.reorder(work, ComparisonCriterion, payload.ids)
    return changed(work)


@router.put(_CRITERION, response_model=PartsChanged)
def update_criterion(criterion_id: UUID, payload: CriterionUpdate, work: parts.Work = Depends(editing)):
    """Edits a criterion. 409 when a new type or scoring method cannot keep its values and `discard_scores` is not set, or the
    comparison's type enforces what would change."""
    parts.update_criterion(work, parts.criterion_or_404(work.db, work.comparison.id, criterion_id), payload)
    return changed(work)


@router.delete(_CRITERION, response_model=PartsChanged)
def remove_criterion(criterion_id: UUID, work: parts.Work = Depends(editing)):
    """Deletes a criterion with its scores. 409 when the comparison's type enforces it."""
    parts.remove_criterion(work, parts.criterion_or_404(work.db, work.comparison.id, criterion_id))
    return changed(work)


@router.put("/weights", response_model=PartsChanged)
def update_weights(payload: WeightsUpdate, work: parts.Work = Depends(editing)):
    """Sets the weights of a direct weighting, or the order of importance of a ranked one."""
    edits.check_version(work.comparison, payload.row_version)
    parts.update_weights(work, payload)
    return changed(work)


@router.get("/weight-judgements", response_model=JudgementsOut)
def list_weight_judgements(
    project_id: UUID, comparison_id: UUID, _: User = Depends(require_view), db: Session = Depends(get_db),
):
    """The pairwise answers about which criterion matters more, and the weights they give."""
    return reading.judgements_out(db, edits.comparison_or_404(db, project_id, comparison_id), None)


@router.put("/weight-judgements", response_model=JudgementsSaved)
def update_weight_judgements(payload: JudgementsUpdate, work: parts.Work = Depends(editing)):
    """Adds, changes or withdraws answers about the criteria. Every answer not named is kept."""
    replaced = scoring.write_weight_judgements(work, payload)
    return JudgementsSaved(replaced_proposals=replaced, **changed(work).model_dump())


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
def add_option(payload: OptionCreate, work: parts.Work = Depends(editing)):
    """Adds an option: anything that could be chosen, which may name a record."""
    option_id = parts.add_option(work, payload).id
    return OptionSaved(option_id=option_id, **changed(work).model_dump())


@router.post("/options/from-records", response_model=OptionsAdded, status_code=status.HTTP_201_CREATED)
def add_options_from_records(payload: OptionsFromRecords, work: parts.Work = Depends(editing)):
    """Adds one option for each record, named by its code and title. A record that is an option already is left out."""
    added, present = parts.add_options_from_records(work, payload)
    ids = [option.id for option in added]
    return OptionsAdded(option_ids=ids, already_present=present, **changed(work).model_dump())


@router.put("/options/order", response_model=PartsChanged)
def order_options(payload: PartOrder, work: parts.Work = Depends(editing)):
    """Sets the order the options are listed in."""
    edits.check_version(work.comparison, payload.row_version)
    parts.reorder(work, ComparisonOption, payload.ids)
    return changed(work)


@router.put(_OPTION, response_model=PartsChanged)
def update_option(option_id: UUID, payload: OptionUpdate, work: parts.Work = Depends(editing)):
    """Edits an option."""
    parts.update_option(work, parts.option_or_404(work.db, work.comparison.id, option_id), payload)
    return changed(work)


@router.delete(_OPTION, response_model=PartsChanged)
def remove_option(option_id: UUID, work: parts.Work = Depends(editing)):
    """Deletes an option with its scores and files."""
    parts.remove_option(work, parts.option_or_404(work.db, work.comparison.id, option_id))
    return changed(work)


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
def remove_option_file(option_id: UUID, file_id: UUID, work: parts.Work = Depends(editing)):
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
def update_scores(payload: ScoresUpdate, work: parts.Work = Depends(giving)):
    """Writes the agreed values of up to 1,000 cells. Every other cell, and every field left out, is kept. Where evaluators
    scored independently it needs the right to moderate, their scores to be open, and a rationale where they differ by the
    spread threshold or the score is outside their range. A text or number that is entered once needs the right to edit, at any
    time."""
    scoring.write_scores(work, payload.scores)
    return changed(work)


@router.post("/scores/confirm", response_model=ScoresConfirmed)
def confirm_scores(payload: ScoresConfirm, work: parts.Work = Depends(confirming)):
    """Confirms that scores marked for reassessment still stand; a person does it, not an AI client. It is also allowed
    when the comparison is concluded or approved, because it changes no content."""
    confirmed = scoring.confirm(work, payload.cells)
    return ScoresConfirmed(confirmed=confirmed, **changed(work).model_dump())


def criterion_in_pairs(db: Session, comparison_id: UUID, criterion_id: UUID) -> ComparisonCriterion:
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
    return reading.judgements_out(db, comparison, criterion_in_pairs(db, comparison.id, criterion_id))


@router.put(f"{_CRITERION}/judgements", response_model=JudgementsSaved)
def update_option_judgements(criterion_id: UUID, payload: JudgementsUpdate, work: parts.Work = Depends(agreeing)):
    """Adds, changes or withdraws agreed answers about the options. Every answer not named is kept. Rights and rationale are as
    for agreed scores."""
    replaced = scoring.write_option_judgements(work, criterion_in_pairs(work.db, work.comparison.id, criterion_id), payload)
    return JudgementsSaved(replaced_proposals=replaced, **changed(work).model_dump())


@router.get("/ranking", response_model=RankingOut)
def get_ranking(project_id: UUID, comparison_id: UUID, _: User = Depends(require_view), db: Session = Depends(get_db)):
    """The result: each option's total, rank and state, and how far each weight can move before the result changes."""
    return reading.ranking_out(db, edits.comparison_or_404(db, project_id, comparison_id))
