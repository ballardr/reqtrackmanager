"""
Module: modules.decisions.comparisons.project_routes

The project API of options comparisons: the records, their moves, their files, the project's type list and its settings.

Responsibilities:
- `/comparisons`: list, create, read and edit; start, approve, return and reopen; attached files. Concluding is in
  `conclusion_routes`.
- `/comparison-types`: the project's view of the type list, through the shared registrar.
- `/comparison-settings`: whether a Concluded comparison counts as approved, and who moderates independent scores.

Design decisions:
- Every route answers 404 while the Options comparisons part is off for the project; Decisions may be off.
- Withdraw, Abandon, Reinstate and Restart, comments, tags, places and links are the shared routes every type uses.
- A move and a file change lock the row, so of two people deciding at once the second meets the state the first one left,
  and no file reaches a comparison while it is being concluded.
- Approve and Return, and reopening an approved comparison, change an approval, so through MCP they need the project and
  its organisation to allow AI approvals.

Dependencies: `edits`, `service`, `services.lifecycles`, `services.project_scope`, `services.vocabulary_endpoints`.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_request_channel
from app.models.enums import PrincipalType
from app.models.project import Project
from app.models.user import User
from app.modules.decisions.comparisons import attachments, edits, service, template_use
from app.modules.decisions.comparisons.configuration_settings import SETTING_KEYS
from app.modules.decisions.comparisons.enums import ComparisonStatus
from app.modules.decisions.comparisons.models import ComparisonOption, OptionsComparison
from app.modules.decisions.comparisons.references import record_codes
from app.modules.decisions.comparisons.schemas import (
    REASON_LIMIT,
    TYPE_SCHEMAS,
    ComparisonApprove,
    ComparisonCreate,
    ComparisonMove,
    ComparisonOut,
    ComparisonReasonMove,
    ComparisonSettingsOut,
    ComparisonSettingsUpdate,
    ComparisonUpdate,
    RecommendedOption,
)
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE, COMPARISON_SUBCOMPONENT_KEY, DECISIONS_MODULE_KEY
from app.schemas.file import FileAssetOut
from app.services import approval_separation, configuration_enforcement
from app.services.client_date import effective_today
from app.services.lifecycles import lifecycle_for, next_states
from app.services.lookups import project_or_404
from app.services.principals import label_of, principal_labels, principal_ref
from app.services.project_scope import ProjectScope
from app.services.rbac import require_ai_approvals_enabled, require_project_manage, require_project_subcomponent_enabled
from app.services.tags import TagFilter
from app.services.vocabulary_endpoints import register_project_vocabulary

router = APIRouter(tags=["decisions-comparisons"])

require_view = require_project_subcomponent_enabled(DECISIONS_MODULE_KEY, COMPARISON_SUBCOMPONENT_KEY)

_COMPARISON = "/comparisons/{comparison_id}"

register_project_vocabulary(
    router, path="/comparison-types", vocabulary=service.COMPARISON_TYPES, entity_type="comparison_type",
    view_dependency=require_view, require_manage=service.require_manage, schemas=TYPE_SCHEMAS,
)


def comparisons_out(
    db: Session, project_id: UUID, comparisons: Sequence[OptionsComparison], *, listed: bool = False,
) -> list[ComparisonOut]:
    """The responses for comparisons of one project, with every name and the project's lifecycle read once.

    Args:
        db: Active session (read only).
        project_id: The project that owns them.
        comparisons: The comparisons.
        listed: They are rows of a list, which names no part but the recommended options.
    """
    if not comparisons:
        return []
    labels = principal_labels(db, [
        ref for c in comparisons for ref in (
            principal_ref(c.owner_type, c.owner_id), principal_ref(c.moderator_type, c.moderator_id),
            principal_ref("user", c.concluded_by_id) if c.concluded_by_id else None,
            principal_ref("user", c.approved_by_id) if c.approved_by_id else None,
        )
    ])
    names = service.comparison_type_names(db, [c.comparison_type_id for c in comparisons])
    lifecycle = lifecycle_for(db, project_id, COMPARISON_ARTEFACT_TYPE)
    moves = {s: [ComparisonStatus(n) for n in next_states(lifecycle, s.value)] for s in {c.status for c in comparisons}}
    today = effective_today()
    recommended: dict[UUID, list[RecommendedOption]] = {}
    for comparison_id, option_id, label in db.execute(
        select(ComparisonOption.comparison_id, ComparisonOption.id, ComparisonOption.label)
        .where(ComparisonOption.comparison_id.in_([c.id for c in comparisons]), ComparisonOption.is_recommended.is_(True))
        .order_by(ComparisonOption.position, ComparisonOption.id)
    ).tuples():
        recommended.setdefault(comparison_id, []).append(RecommendedOption(id=option_id, label=label))

    codes = record_codes(db, [c.id for c in comparisons], recommended_only=listed)

    def person(user_id: UUID | None) -> str | None:
        found = label_of(labels, "user", user_id) if user_id else None
        return found.label if found else None

    return [
        ComparisonOut(
            id=c.id, project_id=c.project_id, unique_code=c.unique_code, title=c.title, question=c.question,
            comparison_type_id=c.comparison_type_id, comparison_type_name=names.get(c.comparison_type_id), status=c.status,
            allowed_next_statuses=moves[c.status], owner=labels[(c.owner_type, c.owner_id)],
            moderator=label_of(labels, c.moderator_type, c.moderator_id), due_date=c.due_date,
            is_overdue=edits.is_overdue(c, today), scale_min=c.scale_min, scale_max=c.scale_max,
            weighting_method=c.weighting_method, scoring_mode=c.scoring_mode, spread_threshold=c.spread_threshold,
            scoring_opened_at=c.scoring_opened_at, scoring_opened_reason=c.scoring_opened_reason,
            rescored_after_opening=c.rescored_after_opening, summary=c.summary, recommendation=c.recommendation,
            recommendation_reason=c.recommendation_reason, recommended_options=recommended.get(c.id, []), record_codes=codes.get(c.id, []),
            concluded_at=c.concluded_at, concluded_by_id=c.concluded_by_id, concluded_by_name=person(c.concluded_by_id),
            approved_at=c.approved_at, approved_by_id=c.approved_by_id, approved_by_name=person(c.approved_by_id),
            approval_comment=c.approval_comment, status_reason=c.status_reason, creator_id=c.creator_id,
            is_locked=edits.is_locked(c), row_version=c.row_version, created_at=c.created_at, updated_at=c.updated_at,
        )
        for c in comparisons
    ]


def _saved(db: Session, comparison: OptionsComparison) -> ComparisonOut:
    """Commits and returns the comparison as stored. The response is built first: a commit drops the settings the request has
    read, and the moves offered next would read each of them again."""
    db.flush()
    db.refresh(comparison)
    out = comparisons_out(db, comparison.project_id, [comparison])[0]
    db.commit()
    return out


def _move(db: Session, comparison: OptionsComparison, make: Callable[[], None]) -> ComparisonOut:
    """Makes a move and saves it.

    Raises:
        HTTPException: 409 with the path's own message for a move it refuses.
    """
    try:
        make()
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return _saved(db, comparison)


# --- records ----------------------------------------------------------------------------------------------------------


@router.post("/comparisons", response_model=ComparisonOut, status_code=status.HTTP_201_CREATED)
def create_comparison(
    project_id: UUID, payload: ComparisonCreate, current_user: User = Depends(require_view), db: Session = Depends(get_db),
    channel: str = Depends(get_request_channel),
):
    """Creates a draft with the scoring settings and criteria of its type's template. With `apply_template` false it
    starts with only the criteria the type enforces. Needs a Comparison Lead, or the manage permission for the type chosen."""
    project = project_or_404(db, project_id)
    comparison = edits.stage_comparison(
        db, project, current_user, title=payload.title, comparison_type_id=payload.comparison_type_id,
        question=payload.question, owner=payload.owner, moderator=payload.moderator, due_date=payload.due_date,
    )
    template_use.fill_new(
        db, project, comparison, current_user, via_ai=channel == "mcp", whole=payload.apply_template,
    )
    return _saved(db, comparison)


@router.get("/comparisons", response_model=list[ComparisonOut])
def list_comparisons(
    project_id: UUID,
    comparison_type_id: UUID | None = None,
    status_filter: ComparisonStatus | None = Query(None, alias="status"),
    owner_type: PrincipalType = PrincipalType.USER,
    owner_id: UUID | None = None,
    owner_mine: bool = False,
    overdue: bool = False,
    search: str | None = None,
    include_archived: bool = False,
    tag_filter: TagFilter = Depends(),
    current_user: User = Depends(require_view), db: Session = Depends(get_db),
    project_scope: ProjectScope = Depends(),
):
    """The project's comparisons, oldest first, and those of the related projects `project_scope` asks for. Withdrawn and
    abandoned ones are left out unless `include_archived` is set or `status` names such a state. `owner_mine` keeps the
    caller's own and their groups'; `overdue` keeps unfinished ones past their due date on the caller's day."""

    def rows_for(pid: UUID) -> list:
        """This endpoint's rows for one project of the scope."""
        found = edits.filter_comparisons(
            db, current_user, pid, include_ended=include_archived, comparison_type_id=comparison_type_id,
            status_filter=status_filter, owner_type=owner_type, owner_id=owner_id, owner_mine=owner_mine, overdue=overdue,
        )
        found = edits.search_comparisons(tag_filter.keep(db, pid, COMPARISON_ARTEFACT_TYPE, found), search)
        return comparisons_out(db, pid, found, listed=True)

    return project_scope.collect(
        db, project_or_404(db, project_id), current_user.id, COMPARISON_ARTEFACT_TYPE, rows_for,
        gate=(DECISIONS_MODULE_KEY, COMPARISON_SUBCOMPONENT_KEY),
    )


@router.get(_COMPARISON, response_model=ComparisonOut)
def get_comparison(
    project_id: UUID, comparison_id: UUID, _: User = Depends(require_view), db: Session = Depends(get_db),
):
    """One comparison."""
    return comparisons_out(db, project_id, [edits.comparison_or_404(db, project_id, comparison_id)])[0]


@router.put(_COMPARISON, response_model=ComparisonOut)
def update_comparison(
    project_id: UUID, comparison_id: UUID, payload: ComparisonUpdate,
    current_user: User = Depends(require_view), db: Session = Depends(get_db),
):
    """Edits a draft or a comparison in progress. Its owner or a Comparison Lead may. 409 when the comparison is locked or
    `row_version` is out of date."""
    comparison = edits.comparison_or_404(db, project_id, comparison_id, lock=True)
    project = project_or_404(db, project_id)
    service.require_edit(db, current_user, project, comparison)
    edits.check_version(comparison, payload.row_version)
    changes = {name: getattr(payload, name) for name in ComparisonUpdate.model_fields if name != "row_version"}
    edits.stage_comparison_update(db, project, comparison, current_user, changes)
    return _saved(db, comparison)


# --- moves ------------------------------------------------------------------------------------------------------------


@router.post(f"{_COMPARISON}/start", response_model=ComparisonOut)
def start_comparison(
    project_id: UUID, comparison_id: UUID, payload: ComparisonMove,
    current_user: User = Depends(require_view), db: Session = Depends(get_db), channel: str = Depends(get_request_channel),
):
    """Moves a draft to In progress. Its owner or a Comparison Lead may."""
    comparison = edits.comparison_or_404(db, project_id, comparison_id, lock=True)
    service.require_edit(db, current_user, project_or_404(db, project_id), comparison)
    edits.check_version(comparison, payload.row_version)
    return _move(db, comparison, lambda: service.start(db, comparison, current_user, via_mcp=channel == "mcp"))


@router.post(f"{_COMPARISON}/approve", response_model=ComparisonOut)
def approve_comparison(
    project_id: UUID, comparison_id: UUID, payload: ComparisonApprove,
    current_user: User = Depends(require_view), db: Session = Depends(get_db), channel: str = Depends(get_request_channel),
):
    """Approves a concluded comparison and everything in it, which changes no Decision. Needs an approver under the
    project's approval policy, separated from the creator where the project requires it."""
    project = project_or_404(db, project_id)
    if channel == "mcp":
        require_ai_approvals_enabled(db, project)
    comparison = edits.comparison_or_404(db, project_id, comparison_id, lock=True)
    service.require_approver(db, current_user, project, comparison)
    edits.check_version(comparison, payload.row_version)
    comment = (payload.comment or "").strip() or None
    edits.check_markdown({"approval_comment": comment}, {"approval_comment": REASON_LIMIT})
    self_approved = False
    if comparison.status is ComparisonStatus.CONCLUDED:
        self_approved = approval_separation.enforce_record_approval(
            db, user=current_user, artefact_type=COMPARISON_ARTEFACT_TYPE, record=comparison, comment=comment,
        )
    return _move(
        db, comparison,
        lambda: service.approve(
            db, comparison, current_user, comment=comment, self_approved=self_approved, via_mcp=channel == "mcp",
        ),
    )


@router.post(f"{_COMPARISON}/return", response_model=ComparisonOut)
def return_comparison(
    project_id: UUID, comparison_id: UUID, payload: ComparisonReasonMove,
    current_user: User = Depends(require_view), db: Session = Depends(get_db), channel: str = Depends(get_request_channel),
):
    """Returns a concluded comparison to work with a reason. Needs an approver."""
    project = project_or_404(db, project_id)
    if channel == "mcp":
        require_ai_approvals_enabled(db, project)
    comparison = edits.comparison_or_404(db, project_id, comparison_id, lock=True)
    service.require_approver(db, current_user, project, comparison)
    edits.check_version(comparison, payload.row_version)
    edits.check_markdown({"reason": payload.reason}, {"reason": REASON_LIMIT})
    return _move(
        db, comparison,
        lambda: service.return_to_work(db, comparison, current_user, reason=payload.reason, via_mcp=channel == "mcp"),
    )


@router.post(f"{_COMPARISON}/reopen", response_model=ComparisonOut)
def reopen_comparison(
    project_id: UUID, comparison_id: UUID, payload: ComparisonReasonMove,
    current_user: User = Depends(require_view), db: Session = Depends(get_db), channel: str = Depends(get_request_channel),
):
    """Reopens a concluded or approved comparison with a reason; it then needs its own conclusion and approval. Its owner
    or a Comparison Lead may."""
    project = project_or_404(db, project_id)
    comparison = edits.comparison_or_404(db, project_id, comparison_id, lock=True)
    service.require_edit(db, current_user, project, comparison)
    if channel == "mcp" and comparison.status is ComparisonStatus.APPROVED:
        require_ai_approvals_enabled(db, project)
    edits.check_version(comparison, payload.row_version)
    edits.check_markdown({"reason": payload.reason}, {"reason": REASON_LIMIT})
    return _move(
        db, comparison, lambda: service.reopen(db, comparison, current_user, reason=payload.reason, via_mcp=channel == "mcp"),
    )


# --- files ------------------------------------------------------------------------------------------------------------


@router.post(f"{_COMPARISON}/files", response_model=FileAssetOut, status_code=status.HTTP_201_CREATED)
async def upload_comparison_file(
    project_id: UUID, comparison_id: UUID, file: UploadFile = File(...),
    current_user: User = Depends(require_view), db: Session = Depends(get_db),
):
    """Attaches a file to a comparison that is a draft or in progress. Its owner or a Comparison Lead may."""
    project = project_or_404(db, project_id)
    service.require_edit(db, current_user, project, edits.comparison_or_404(db, project_id, comparison_id))
    data = await file.read()
    comparison = edits.comparison_or_404(db, project_id, comparison_id, lock=True)
    edits.require_unlocked(comparison)
    asset = attachments.attach(
        db, project, comparison, current_user, filename=file.filename, content_type=file.content_type, data=data,
    )
    db.commit()
    db.refresh(asset)
    return asset


@router.get(f"{_COMPARISON}/files", response_model=list[FileAssetOut])
def list_comparison_files(
    project_id: UUID, comparison_id: UUID, _: User = Depends(require_view), db: Session = Depends(get_db),
):
    """The files attached to the comparison as a whole."""
    return attachments.files_of(db, edits.comparison_or_404(db, project_id, comparison_id))


@router.delete(f"{_COMPARISON}/files/{{file_id}}", status_code=status.HTTP_204_NO_CONTENT)
def remove_comparison_file(
    project_id: UUID, comparison_id: UUID, file_id: UUID,
    current_user: User = Depends(require_view), db: Session = Depends(get_db),
):
    """Removes a file from a comparison that is a draft or in progress. Its owner or a Comparison Lead may."""
    project = project_or_404(db, project_id)
    comparison = edits.comparison_or_404(db, project_id, comparison_id, lock=True)
    service.require_edit(db, current_user, project, comparison)
    edits.require_unlocked(comparison)
    attachments.detach(db, comparison, current_user, file_id)
    db.commit()


# --- settings ---------------------------------------------------------------------------------------------------------


def _settings_out(db: Session, project_id: UUID) -> ComparisonSettingsOut:
    found = service.resolve_settings(db, project_id)
    counts, moderation = found.concluded_counts_as_approved, found.moderation_by
    return ComparisonSettingsOut(
        concluded_counts_as_approved=counts.value, concluded_counts_as_approved_source=counts.source,
        own_concluded_counts_as_approved=counts.own, inherited_concluded_counts_as_approved=counts.inherited,
        inherited_concluded_counts_as_approved_source=counts.inherited_source,
        moderation_by=moderation.value, moderation_by_source=moderation.source, own_moderation_by=moderation.own,
        inherited_moderation_by=moderation.inherited, inherited_moderation_by_source=moderation.inherited_source,
    )


@router.get("/comparison-settings", response_model=ComparisonSettingsOut)
def get_comparison_settings(project_id: UUID, _: User = Depends(require_view), db: Session = Depends(get_db)):
    """What applies to the project's comparisons, where each value comes from, and what the project has chosen itself."""
    return _settings_out(db, project_id)


@router.put("/comparison-settings", response_model=ComparisonSettingsOut)
def update_comparison_settings(
    project_id: UUID, payload: ComparisonSettingsUpdate, current_user: User = Depends(require_view),
    project: Project = Depends(require_project_manage), db: Session = Depends(get_db),
):
    """Sets the project's own choices. Null removes one, so the project follows its parent project and then the organisation;
    a setting left out is kept. Needs the right to manage the project. 409 when a governance profile locks the setting."""
    choices = payload.choices()
    service.set_settings(db, project, choices, actor_id=current_user.id)
    for name in sorted(choices):
        configuration_enforcement.require_locked_values_held(db, project, SETTING_KEYS[name])
    configuration_enforcement.sync_project_tree(db, project, actor=current_user)
    db.commit()
    return _settings_out(db, project_id)
