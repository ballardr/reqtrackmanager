"""
Module: routers.withdrawal

The standard end-state moves for every record type that declares `StateAccess` on its lifecycle, one set of routes
instead of one per type:
- `GET .../artefacts/{type}/{id}/end-state`: the record's state kind, its end overlay (reason, note, successor,
  window) and which moves the caller may make now.
- `POST .../withdraw`, `.../abandon`, `.../archive` (the released call, accepted as Abandon or Withdraw), `.../reinstate`,
  `.../restart`, `.../reopen`: the moves of `services.withdrawal`.
- The end reason lists (organisation tier, and a project's view with hide, restore and own reasons) and the
  reinstate window settings of an organisation and of a project.
Project routes sit under `/projects/{project_id}`, and the same moves for a record the organisation owns under
`/orgs/{organization_id}`.

Authorisation: reading follows the record (a record the caller cannot open is a 404); each move is the type's own entry
guard for the state entered, so the approval right, separation and policy apply as for approving; the reason lists need
project settings authority or an organisation administrator, like the other vocabularies; the window needs the same.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_request_channel
from app.models.enums import OrgRole
from app.models.project import Project
from app.models.record_outcome import OrganizationReinstateWindow, ProjectReinstateWindow, RecordOutcome
from app.models.user import User
from app.modules.registry import (
    STATE_KIND_ABANDONED,
    STATE_KIND_APPROVED,
    STATE_KIND_REJECTED,
    STATE_KIND_WITHDRAWN,
    get_not_abandonable_types,
    get_organization_artefact_summary,
    working_states,
)
from app.schemas.stale_policy import StaleStateOut
from app.schemas.withdrawal import (
    ArchiveIn,
    CommentIn,
    EndStateOut,
    OutcomeOut,
    ReasonEffectiveOut,
    ReasonOrgCreate,
    ReasonOrgOut,
    ReasonOrgUpdate,
    ReasonProjectCreate,
    ReasonProjectOut,
    ReasonProjectOverride,
    ReinstateWindowIn,
    ReinstateWindowOut,
    RestartedOut,
    WithdrawIn,
)
from app.services import lifecycle_parts, link_review, record_staleness, record_summaries
from app.services import withdrawal as svc
from app.services.audit import change_detail, log_event
from app.services.end_reasons import END_REASONS, seed_org_reasons
from app.services.lifecycles import validated_type
from app.services.link_graph import ArtefactResolver
from app.services.lookups import project_or_404
from app.services.permissions import encode_permission
from app.services.rbac import (
    can_manage_project_settings,
    get_effective_permissions,
    is_org_admin,
    permission_satisfied,
    require_ai_approvals_enabled,
    require_org_role,
    require_project_view,
)
from app.services.tags import require_visible_record
from app.services.vocabulary_endpoints import VocabularySchemas, register_org_vocabulary, register_project_vocabulary

router = APIRouter(prefix="/api/v1/projects/{project_id}", tags=["withdrawal"])
org_router = APIRouter(prefix="/api/v1/orgs/{organization_id}", tags=["withdrawal"])

_ANY_ORG_MEMBER = require_org_role(OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR, OrgRole.MEMBER)
_SCHEMAS = VocabularySchemas(
    org_create=ReasonOrgCreate, org_update=ReasonOrgUpdate, org_out=ReasonOrgOut, effective_out=ReasonEffectiveOut,
    project_create=ReasonProjectCreate, project_override=ReasonProjectOverride, project_out=ReasonProjectOut,
)


# --- reading ------------------------------------------------------------------------------------


def _outcome_out(db: Session, owner: svc.RecordOwner, row: RecordOutcome, *, may_reinstate: bool, user: User) -> OutcomeOut:
    """The overlay with the window it is in and the code and title of its successor.

    The successor's code and title are given only to a caller who may view records of the successor's type in the owner's
    project, so naming a successor never reveals a record the caller could not open.
    """
    window = svc.reinstate_window(db, owner)
    label = None
    if (
        row.successor_type is not None and row.successor_id is not None and owner.project_id is not None
        and permission_satisfied(
            get_effective_permissions(db, user.id, project_id=owner.project_id), encode_permission(row.successor_type, "view"),
        )
    ):
        found = record_summaries.read_summaries(db, owner.project_id, row.successor_type, [row.successor_id])
        label = found[row.successor_id].label if row.successor_id in found else None
    closes = svc.window_closes_at(row, window)
    open_now = row.end_kind == STATE_KIND_WITHDRAWN and window.days != 0 and (closes is None or datetime.now(UTC) <= closes)
    return OutcomeOut(
        end_kind=row.end_kind, reason_kind=row.reason_kind, reason_name=row.reason_name, note=row.note,
        successor_type=row.successor_type, successor_id=row.successor_id, successor_label=label, previous_state=row.previous_state,
        acted_by=row.acted_by, withdrawn_at=row.created_at, window_days=window.days, window_source=window.source,
        reinstate_until=closes, can_reinstate=open_now and may_reinstate,
    )


def _allowed(fn, *args) -> bool:
    """Whether a guard admits the caller (it raises 403 when it does not)."""
    try:
        fn(*args)
    except HTTPException:
        return False
    return True


def _end_state(db: Session, user: User, artefact_type: str, record_id: UUID) -> EndStateOut:
    """The record's end-state summary for the caller."""
    _, definition = validated_type(artefact_type)
    if definition.access is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That record type has no end states.")
    owner = svc.owner_of(db, definition, record_id)
    state = definition.access.current(db, record_id)
    if state is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Record not found.")
    kind = definition.state_kinds.get(state)
    outcome = svc.outcome_of(db, artefact_type, record_id)
    withdraw_target = svc._target_of_kind(definition, state, STATE_KIND_WITHDRAWN) if kind == STATE_KIND_APPROVED else None
    abandon_target = (
        svc._target_of_kind(definition, state, STATE_KIND_ABANDONED)
        if state in working_states(definition) and artefact_type not in get_not_abandonable_types() else None
    )
    restart_ok = kind in (STATE_KIND_WITHDRAWN, STATE_KIND_REJECTED, STATE_KIND_ABANDONED) and (
        definition.path[0] in definition.transitions.get(state, frozenset())
        or (kind == STATE_KIND_WITHDRAWN and svc.restarts_as_copy(definition, artefact_type, owner))
    )
    reinstate_target = None
    if kind == STATE_KIND_WITHDRAWN:
        reinstate_target = svc._target_of_kind(definition, state, STATE_KIND_APPROVED)
        if outcome is not None and outcome.previous_state in definition.transitions.get(state, ()):
            reinstate_target = outcome.previous_state
    may_reinstate = reinstate_target is not None and _allowed(svc._guard, db, user, definition, owner, record_id, reinstate_target)
    stale, can_confirm = record_staleness.stale_state(db, user, artefact_type, record_id)
    return EndStateOut(
        state=state, kind=kind,
        outcome=None if outcome is None else _outcome_out(db, owner, outcome, may_reinstate=may_reinstate, user=user),
        can_withdraw=withdraw_target is not None and _allowed(svc._guard, db, user, definition, owner, record_id, withdraw_target),
        can_abandon=abandon_target is not None and _allowed(svc._guard, db, user, definition, owner, record_id, abandon_target),
        can_reinstate=may_reinstate and outcome is not None and _outcome_out(db, owner, outcome, may_reinstate=True, user=user).can_reinstate,
        can_restart=restart_ok and _allowed(svc._guard, db, user, definition, owner, record_id, definition.path[0]),
        reopen_to=svc.reopen_targets(definition, state),
        links_to_review=len(link_review.marked_links_of(db, artefact_type, [record_id]).get(record_id, [])),
        has_parts=lifecycle_parts.provider_of(artefact_type) is not None,
        stale=None if stale is None else StaleStateOut(**vars(stale), can_confirm=can_confirm),
    )


def _project_record(db: Session, project_id: UUID, user: User, artefact_type: str, record_id: UUID) -> Project:
    """The project, after checking that the caller can open the record from it.

    Raises:
        HTTPException: 404 for a record the caller cannot open."""
    project = project_or_404(db, project_id)
    require_visible_record(ArtefactResolver(db, project, user.id), project, artefact_type, record_id)
    return project


def _org_record(db: Session, organization_id: UUID, artefact_type: str, record_id: UUID) -> None:
    """Checks that the organisation owns the record.

    Raises:
        HTTPException: 404 when it does not."""
    validated_type(artefact_type)
    if get_organization_artefact_summary(db, organization_id, artefact_type, record_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Record not found.")


@router.get("/artefacts/{artefact_type}/{record_id}/end-state", response_model=EndStateOut)
def get_project_end_state(
    project_id: UUID, artefact_type: str, record_id: UUID, current_user: User = Depends(require_project_view),
    db: Session = Depends(get_db),
) -> EndStateOut:
    """The record's state kind, withdrawal overlay and the end-state moves the caller may make."""
    _project_record(db, project_id, current_user, artefact_type, record_id)
    return _end_state(db, current_user, artefact_type, record_id)


@org_router.get("/artefacts/{artefact_type}/{record_id}/end-state", response_model=EndStateOut)
def get_org_end_state(
    organization_id: UUID, artefact_type: str, record_id: UUID, current_user: User = Depends(_ANY_ORG_MEMBER),
    db: Session = Depends(get_db),
) -> EndStateOut:
    """The end-state summary of a record the organisation owns."""
    _org_record(db, organization_id, artefact_type, record_id)
    return _end_state(db, current_user, artefact_type, record_id)


# --- the moves ----------------------------------------------------------------------------------


def _request(body: WithdrawIn) -> svc.EndRequest:
    """The service request of a body."""
    return svc.EndRequest(
        reason_id=body.reason_id, reason_kind=body.reason_kind, note=body.note, successor_type=body.successor_type,
        successor_id=body.successor_id,
    )


def _apply(db: Session, user: User, artefact_type: str, record_id: UUID, move) -> EndStateOut:
    """Runs one move, commits and returns the record's end-state summary. A move that returns what a Restart produced adds
    the new record to the answer."""
    result = move()
    db.commit()
    out = _end_state(db, user, artefact_type, record_id)
    if isinstance(result, svc.Restarted) and result.copy_id is not None and result.copy_code is not None:
        out.restarted_as = RestartedOut(
            id=result.copy_id, code=result.copy_code, links_copied=result.links_copied, links_skipped=result.links_skipped,
        )
    return out


@router.post("/artefacts/{artefact_type}/{record_id}/withdraw", response_model=EndStateOut)
def withdraw_in_project(
    project_id: UUID, artefact_type: str, record_id: UUID, body: WithdrawIn,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
    channel: str = Depends(get_request_channel),
) -> EndStateOut:
    """Withdraws an approved record with a reason, and the parts named in `parts` with it.

    Through MCP it needs the project's and organisation's AI approval switches.
    """
    project = _project_record(db, project_id, current_user, artefact_type, record_id)
    if channel == "mcp":
        require_ai_approvals_enabled(db, project)
    def withdraw_with_parts():
        outcome = svc.withdraw(db, current_user, artefact_type, record_id, _request(body))
        if body.parts:
            lifecycle_parts.withdraw_parts(
                db, current_user, project, artefact_type, record_id,
                [lifecycle_parts.PartRef(p.artefact_type, p.id) for p in body.parts], _request(body),
            )
        return outcome

    return _apply(db, current_user, artefact_type, record_id, withdraw_with_parts)


@router.post("/artefacts/{artefact_type}/{record_id}/abandon", response_model=EndStateOut)
def abandon_in_project(
    project_id: UUID, artefact_type: str, record_id: UUID, body: WithdrawIn,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> EndStateOut:
    """Abandons a record that is not yet in force, with a reason; a type with no Abandon is refused (409)."""
    _project_record(db, project_id, current_user, artefact_type, record_id)
    return _apply(db, current_user, artefact_type, record_id,
                  lambda: svc.abandon(db, current_user, artefact_type, record_id, _request(body)))


@router.post("/artefacts/{artefact_type}/{record_id}/archive", response_model=EndStateOut)
def archive_in_project(
    project_id: UUID, artefact_type: str, record_id: UUID, body: ArchiveIn,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
    channel: str = Depends(get_request_channel),
) -> EndStateOut:
    """Archives an approved record: a withdrawal with the reason Archived that also hides it.

    Through MCP it needs the project's and organisation's AI approval switches.
    """
    project = _project_record(db, project_id, current_user, artefact_type, record_id)
    if channel == "mcp":
        require_ai_approvals_enabled(db, project)
    return _apply(db, current_user, artefact_type, record_id, lambda: svc.archive_record(
        db, current_user, artefact_type, record_id, body.note))


@router.post("/artefacts/{artefact_type}/{record_id}/reinstate", response_model=EndStateOut)
def reinstate_in_project(
    project_id: UUID, artefact_type: str, record_id: UUID, body: CommentIn,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
    channel: str = Depends(get_request_channel),
) -> EndStateOut:
    """Returns a withdrawn record to the state it was in, inside the window.

    Through MCP it needs the project's and organisation's AI approval switches.
    """
    project = _project_record(db, project_id, current_user, artefact_type, record_id)
    if channel == "mcp":
        require_ai_approvals_enabled(db, project)
    return _apply(db, current_user, artefact_type, record_id,
                  lambda: svc.reinstate(db, current_user, artefact_type, record_id, body.comment or ""))


@router.post("/artefacts/{artefact_type}/{record_id}/restart", response_model=EndStateOut)
def restart_in_project(
    project_id: UUID, artefact_type: str, record_id: UUID, body: CommentIn,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> EndStateOut:
    """Starts a withdrawn record again as a copy that carries its links, or returns a rejected or abandoned one to Draft."""
    _project_record(db, project_id, current_user, artefact_type, record_id)
    return _apply(db, current_user, artefact_type, record_id,
                  lambda: svc.restart(db, current_user, artefact_type, record_id, body.comment))


@router.post("/artefacts/{artefact_type}/{record_id}/reopen", response_model=EndStateOut)
def reopen_in_project(
    project_id: UUID, artefact_type: str, record_id: UUID, body: CommentIn,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> EndStateOut:
    """Returns a completed record to a state its type allows after completion."""
    _project_record(db, project_id, current_user, artefact_type, record_id)
    return _apply(db, current_user, artefact_type, record_id,
                  lambda: svc.reopen(db, current_user, artefact_type, record_id, body.comment, body.to))


@org_router.post("/artefacts/{artefact_type}/{record_id}/withdraw", response_model=EndStateOut)
def withdraw_in_organization(
    organization_id: UUID, artefact_type: str, record_id: UUID, body: WithdrawIn,
    current_user: User = Depends(_ANY_ORG_MEMBER), db: Session = Depends(get_db),
) -> EndStateOut:
    """Withdraws an approved record the organisation owns."""
    _org_record(db, organization_id, artefact_type, record_id)
    return _apply(db, current_user, artefact_type, record_id,
                  lambda: svc.withdraw(db, current_user, artefact_type, record_id, _request(body)))


@org_router.post("/artefacts/{artefact_type}/{record_id}/abandon", response_model=EndStateOut)
def abandon_in_organization(
    organization_id: UUID, artefact_type: str, record_id: UUID, body: WithdrawIn,
    current_user: User = Depends(_ANY_ORG_MEMBER), db: Session = Depends(get_db),
) -> EndStateOut:
    """Abandons a record the organisation owns that is not yet in force."""
    _org_record(db, organization_id, artefact_type, record_id)
    return _apply(db, current_user, artefact_type, record_id,
                  lambda: svc.abandon(db, current_user, artefact_type, record_id, _request(body)))


@org_router.post("/artefacts/{artefact_type}/{record_id}/archive", response_model=EndStateOut)
def archive_in_organization(
    organization_id: UUID, artefact_type: str, record_id: UUID, body: ArchiveIn,
    current_user: User = Depends(_ANY_ORG_MEMBER), db: Session = Depends(get_db),
) -> EndStateOut:
    """Archives an approved record the organisation owns."""
    _org_record(db, organization_id, artefact_type, record_id)
    return _apply(db, current_user, artefact_type, record_id, lambda: svc.archive_record(
        db, current_user, artefact_type, record_id, body.note))


@org_router.post("/artefacts/{artefact_type}/{record_id}/reinstate", response_model=EndStateOut)
def reinstate_in_organization(
    organization_id: UUID, artefact_type: str, record_id: UUID, body: CommentIn,
    current_user: User = Depends(_ANY_ORG_MEMBER), db: Session = Depends(get_db),
) -> EndStateOut:
    """Reinstates a withdrawn record the organisation owns."""
    _org_record(db, organization_id, artefact_type, record_id)
    return _apply(db, current_user, artefact_type, record_id,
                  lambda: svc.reinstate(db, current_user, artefact_type, record_id, body.comment or ""))


@org_router.post("/artefacts/{artefact_type}/{record_id}/restart", response_model=EndStateOut)
def restart_in_organization(
    organization_id: UUID, artefact_type: str, record_id: UUID, body: CommentIn,
    current_user: User = Depends(_ANY_ORG_MEMBER), db: Session = Depends(get_db),
) -> EndStateOut:
    """Restarts a withdrawn, rejected or abandoned record the organisation owns."""
    _org_record(db, organization_id, artefact_type, record_id)
    return _apply(db, current_user, artefact_type, record_id,
                  lambda: svc.restart(db, current_user, artefact_type, record_id, body.comment))


@org_router.post("/artefacts/{artefact_type}/{record_id}/reopen", response_model=EndStateOut)
def reopen_in_organization(
    organization_id: UUID, artefact_type: str, record_id: UUID, body: CommentIn,
    current_user: User = Depends(_ANY_ORG_MEMBER), db: Session = Depends(get_db),
) -> EndStateOut:
    """Reopens a completed record the organisation owns."""
    _org_record(db, organization_id, artefact_type, record_id)
    return _apply(db, current_user, artefact_type, record_id,
                  lambda: svc.reopen(db, current_user, artefact_type, record_id, body.comment, body.to))


# --- the reasons --------------------------------------------------------------------------------


def _require_org_admin(db: Session, current_user: User, organization_id: UUID) -> None:
    """Gate for changing the organisation's reasons or window.

    Raises:
        HTTPException: 403 unless the caller is an organisation administrator."""
    if not is_org_admin(db, current_user.id, organization_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an organisation administrator may change this.")


def _require_project_settings(db: Session, current_user: User, project: Project) -> None:
    """Gate for changing a project's reasons or window.

    Raises:
        HTTPException: 403 unless the caller has project settings authority."""
    if not can_manage_project_settings(db, current_user, project):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient project permissions.")


register_org_vocabulary(
    org_router, path="/end-reasons", vocabulary=END_REASONS, entity_type="end_reason_definition",
    view_dependency=_ANY_ORG_MEMBER, require_admin=_require_org_admin, schemas=_SCHEMAS,
)
register_project_vocabulary(
    router, path="/end-reasons", vocabulary=END_REASONS, entity_type="end_reason",
    view_dependency=require_project_view, require_manage=_require_project_settings, schemas=_SCHEMAS,
)


# --- the reinstate window -----------------------------------------------------------------------


def _window_out(db: Session, owner: svc.RecordOwner, days: int | None, has_setting: bool) -> ReinstateWindowOut:
    """A tier's own setting with the window in force."""
    effective = svc.reinstate_window(db, owner)
    return ReinstateWindowOut(
        has_setting=has_setting, days=days, effective_days=effective.days, effective_source=effective.source,
    )


@org_router.get("/reinstate-window", response_model=ReinstateWindowOut)
def get_org_window(
    organization_id: UUID, current_user: User = Depends(_ANY_ORG_MEMBER), db: Session = Depends(get_db),
) -> ReinstateWindowOut:
    """The organisation's reinstate window and the one in force for its records."""
    row = db.scalar(select(OrganizationReinstateWindow).where(OrganizationReinstateWindow.organization_id == organization_id))
    return _window_out(db, svc.RecordOwner(organization_id, None), None if row is None else row.days, row is not None)


@org_router.put("/reinstate-window", response_model=ReinstateWindowOut)
def set_org_window(
    organization_id: UUID, body: ReinstateWindowIn, current_user: User = Depends(_ANY_ORG_MEMBER),
    db: Session = Depends(get_db),
) -> ReinstateWindowOut:
    """Sets the organisation's reinstate window (days; `0` never; `null` no limit)."""
    _require_org_admin(db, current_user, organization_id)
    row = db.scalar(select(OrganizationReinstateWindow).where(OrganizationReinstateWindow.organization_id == organization_id))
    before = None if row is None else {"days": row.days}
    if row is None:
        db.add(OrganizationReinstateWindow(organization_id=organization_id, days=body.days))
    else:
        row.days = body.days
    log_event(
        db, entity_type="reinstate_window", entity_id=organization_id, action="updated", actor_id=current_user.id,
        organization_id=organization_id, detail=change_detail(before, {"days": body.days}),
    )
    db.commit()
    return _window_out(db, svc.RecordOwner(organization_id, None), body.days, True)


@org_router.delete("/reinstate-window", response_model=ReinstateWindowOut)
def clear_org_window(
    organization_id: UUID, current_user: User = Depends(_ANY_ORG_MEMBER), db: Session = Depends(get_db),
) -> ReinstateWindowOut:
    """Removes the organisation's setting, so the server default applies."""
    _require_org_admin(db, current_user, organization_id)
    row = db.scalar(select(OrganizationReinstateWindow).where(OrganizationReinstateWindow.organization_id == organization_id))
    if row is not None:
        log_event(
            db, entity_type="reinstate_window", entity_id=organization_id, action="updated", actor_id=current_user.id,
            organization_id=organization_id, detail=change_detail({"days": row.days}, {"days": "default"}),
        )
        db.delete(row)
        db.commit()
    return _window_out(db, svc.RecordOwner(organization_id, None), None, False)


@router.get("/reinstate-window", response_model=ReinstateWindowOut)
def get_project_window(
    project_id: UUID, current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> ReinstateWindowOut:
    """The project's own reinstate window and the one in force for its records."""
    project = project_or_404(db, project_id)
    row = db.scalar(select(ProjectReinstateWindow).where(ProjectReinstateWindow.project_id == project_id))
    return _window_out(db, svc.RecordOwner(project.organization_id, project.id), None if row is None else row.days, row is not None)


@router.put("/reinstate-window", response_model=ReinstateWindowOut)
def set_project_window(
    project_id: UUID, body: ReinstateWindowIn, current_user: User = Depends(require_project_view),
    db: Session = Depends(get_db),
) -> ReinstateWindowOut:
    """Sets the project's reinstate window (days; `0` never; `null` no limit)."""
    project = project_or_404(db, project_id)
    _require_project_settings(db, current_user, project)
    row = db.scalar(select(ProjectReinstateWindow).where(ProjectReinstateWindow.project_id == project_id))
    before = None if row is None else {"days": row.days}
    if row is None:
        db.add(ProjectReinstateWindow(project_id=project_id, days=body.days))
    else:
        row.days = body.days
    log_event(
        db, entity_type="reinstate_window", entity_id=project_id, action="updated", actor_id=current_user.id,
        organization_id=project.organization_id, project_id=project_id, detail=change_detail(before, {"days": body.days}),
    )
    db.commit()
    return _window_out(db, svc.RecordOwner(project.organization_id, project.id), body.days, True)


@router.delete("/reinstate-window", response_model=ReinstateWindowOut)
def clear_project_window(
    project_id: UUID, current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> ReinstateWindowOut:
    """Removes the project's own setting, so its ancestor's, the organisation's or the default applies."""
    project = project_or_404(db, project_id)
    _require_project_settings(db, current_user, project)
    row = db.scalar(select(ProjectReinstateWindow).where(ProjectReinstateWindow.project_id == project_id))
    if row is not None:
        log_event(
            db, entity_type="reinstate_window", entity_id=project_id, action="updated", actor_id=current_user.id,
            organization_id=project.organization_id, project_id=project_id,
            detail=change_detail({"days": row.days}, {"days": "inherit"}),
        )
        db.delete(row)
        db.commit()
    return _window_out(db, svc.RecordOwner(project.organization_id, project.id), None, False)


def seed_reasons_for(db: Session, organization_id: UUID) -> None:
    """Gives an organisation its default reason names (used when an organisation is created)."""
    seed_org_reasons(db, organization_id)
