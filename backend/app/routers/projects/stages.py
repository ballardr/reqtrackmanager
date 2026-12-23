"""
Module: routers.projects.stages

Project stage lifecycle (C-G-08): create/list/rename/delete, movement between
the phases of the stage's workflow (`services.stage_workflows`; entering a
locked phase baselines and locks, C-R-05/C-G-10/C-G-12; entering a closed one
completes the stage, C-P-02/C-P-03), and review-deadline scheduling and
stakeholder responses.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, get_request_channel
from app.models.change_request import ChangeRequestVersion
from app.models.enums import ProjectRole, StagePhaseKind
from app.models.notification import NotificationType
from app.models.project import Project, ProjectStage, StageReviewResponse
from app.models.requirement import Baseline, RequirementVersion
from app.models.stage_workflow import StageWorkflow, StageWorkflowPhase
from app.models.user import User
from app.schemas.project import (
    ProjectStageCreate,
    ProjectStageOut,
    ProjectStageUpdate,
    StageMove,
    StageReviewDeadlineSet,
    StageReviewResponseCreate,
    StageReviewResponseOut,
)
from app.schemas.stage_workflow import StagePreviewOut, StageTransitionRequest, StageUsageOut, UnavailablePhaseOut
from app.services import approval_policy
from app.services.audit import log_event
from app.services.baseline import BaselineRefused, refusal_detail
from app.services.notifications import notify
from app.services.principals import principal_columns, principal_labels, principal_ref, validate_principal
from app.services.rbac import (
    can_manage_project_settings,
    get_effective_project_roles,
    get_project_member_user_ids,
    require_ai_approvals_enabled,
    require_project_manage,
    require_project_manage_or,
    require_project_view,
)
from app.services.stage_order import list_stages_in_order, move_stage_order, next_sort_order
from app.services.stage_usage import stage_usage_preview, stages_in_use
from app.services.stage_workflows import (
    PhaseMoves,
    WorkflowConflict,
    default_workflow,
    effective_workflows,
    may_lock_phases,
    move_needs_ai_approval,
    move_stage,
    move_touches_locked_phase,
    new_stage,
    phase_index,
    phase_kind_of,
    phases_by_workflow,
    stage_name_taken,
    start_phase,
)

router = APIRouter(tags=["projects-stages"])


def _holds_lock_policy_role(db: Session, user: User, project: Project) -> bool:
    """Whether an approval policy of the project names a role `user` holds for requirements (it admits them to the
    locked-phase moves of a stage)."""
    return approval_policy.policy_allows(
        db, user, artefact_type="requirement", organization_id=project.organization_id, project_id=project.id,
    )


_manage_or_lock = require_project_manage_or(_holds_lock_policy_role)


def _stages_out(db: Session, stages: list[ProjectStage], viewer: User | None = None) -> list[ProjectStageOut]:
    """Stage responses with each stage's workflow and phase names, read in a fixed number of queries.

    With a `viewer`, each carries whether that person may enter or leave a locked phase (`can_lock`), whether they
    manage the project (`can_manage`) and whether they may respond to its open review (`can_respond_review`). Each carries the
    phases it cannot move to under the project's lifecycle (`unavailable_phases`).
    """
    project = db.get(Project, stages[0].project_id) if viewer is not None and stages else None
    viewer_roles = get_effective_project_roles(db, viewer.id, project.id) if viewer is not None and project is not None else set()
    can_lock = bool(viewer is not None and project is not None and may_lock_phases(db, viewer, project, viewer_roles))
    is_stakeholder = ProjectRole.STAKEHOLDER in viewer_roles
    can_manage = viewer is not None and project is not None and can_manage_project_settings(db, viewer, project)
    phases = phase_index(db, {s.phase_id for s in stages})
    workflow_ids = {s.workflow_id for s in stages}
    workflows = {
        w.id: w.name for w in db.scalars(select(StageWorkflow).where(StageWorkflow.id.in_(workflow_ids))).all()
    } if workflow_ids else {}
    labels = principal_labels(db, [principal_ref(s.owner_type, s.owner_id) for s in stages])
    moves = PhaseMoves(db, stages[0].project_id, "project_stage") if stages else None
    workflow_phases = phases_by_workflow(db, list(workflow_ids))
    out = []
    for stage in stages:
        phase = phases[stage.phase_id]
        owner_ref = principal_ref(stage.owner_type, stage.owner_id)
        out.append(ProjectStageOut(
            id=stage.id, project_id=stage.project_id, name=stage.name, workflow_id=stage.workflow_id,
            workflow_name=workflows.get(stage.workflow_id, ""), phase_id=phase.id, phase_name=phase.name,
            phase_kind=phase.kind, sort_order=stage.sort_order, is_current=stage.is_current,
            approved_at=stage.approved_at, completed_at=stage.completed_at, completed_by=stage.completed_by,
            review_deadline=stage.review_deadline, can_lock=can_lock, can_manage=can_manage,
            can_respond_review=is_stakeholder and phase.kind == StagePhaseKind.REVIEW and stage.review_deadline is not None,
            owner=labels.get((owner_ref.type.value, owner_ref.id)) if owner_ref is not None else None,
            unavailable_phases=[
                UnavailablePhaseOut(phase_id=u.phase_id, reason=u.reason, turned_off=u.turned_off)
                for u in (moves.unavailable(workflow_phases[stage.workflow_id], stage.phase_id) if moves else ())
            ],
        ))
    return out


def _stage_out(db: Session, stage: ProjectStage, viewer: User | None = None) -> ProjectStageOut:
    return _stages_out(db, [stage], viewer)[0]


def _get_stage(db: Session, project: Project, stage_id: UUID) -> ProjectStage:
    stage = db.get(ProjectStage, stage_id)
    if stage is None or stage.project_id != project.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Stage not found.")
    return stage


def _usable_workflow(db: Session, project: Project, workflow_id: UUID) -> StageWorkflow:
    """The workflow if the project may use it (effective set), else a 400."""
    for workflow in effective_workflows(db, project):
        if workflow.id == workflow_id:
            return workflow
    raise HTTPException(status.HTTP_400_BAD_REQUEST, "workflow_id must be a workflow available to this project.")


@router.post("/{project_id}/stages", response_model=ProjectStageOut, status_code=status.HTTP_201_CREATED)
def create_stage(
    payload: ProjectStageCreate,
    project: Project = Depends(require_project_manage),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Adds a new project stage (C-G-08), at the starting status of the chosen
    workflow (default: the project's default workflow).

    Notifies project members that a new stage has entered its starting status (C-N-01)
    — this is never the "brand new project" case the requirement excludes,
    since a project's very first stage is created directly in
    `create_project`, not through this endpoint.
    """
    if stage_name_taken(db, project.id, payload.name):
        raise HTTPException(status.HTTP_409_CONFLICT, "A stage with this name already exists.")
    workflow = _usable_workflow(db, project, payload.workflow_id) if payload.workflow_id else default_workflow(db, project)
    stage = new_stage(db, project, payload.name, next_sort_order(db, project.id), workflow=workflow)
    log_event(db, entity_type="project_stage", entity_id=stage.id, action="created",
              actor_id=current_user.id, project_id=project.id)
    _notify_stage_transition(db, project, stage, current_user.id)
    db.commit()
    db.refresh(stage)
    return _stage_out(db, stage)


@router.get("/{project_id}/stages", response_model=list[ProjectStageOut])
def list_stages(project_id: UUID, current_user: User = Depends(require_project_view), db: Session = Depends(get_db)):
    return _stages_out(db, list_stages_in_order(db, project_id), current_user)


@router.post("/{project_id}/stages/{stage_id}/move", response_model=list[ProjectStageOut])
def move_stage_in_order(
    project_id: UUID, stage_id: UUID, payload: StageMove,
    project: Project = Depends(require_project_manage), current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Moves a stage earlier or later in the project's stage order, one place (`direction`) or to a 1-based `position`,
    and returns every stage in its new order. Only the order changes; a stage in any status can be moved. A move that
    leaves the order as it was records nothing.

    Raises:
        HTTPException: 404 if the stage is not in the project; 400 if `position` is beyond the last stage.
    """
    stages, moved = move_stage_order(db, project.id, stage_id, direction=payload.direction, position=payload.position)
    if moved:
        log_event(db, entity_type="project_stage", entity_id=stage_id, action="reordered", actor_id=current_user.id,
                  project_id=project.id, organization_id=project.organization_id,
                  detail={"direction": payload.direction, "position": payload.position,
                          "new_position": next(i for i, s in enumerate(stages, 1) if s.id == stage_id)})
    db.commit()
    return _stages_out(db, stages, current_user)


@router.get("/{project_id}/stage-usage", response_model=StageUsageOut)
def get_stage_usage(project_id: UUID, current_user: User = Depends(require_project_view), db: Session = Depends(get_db)) -> StageUsageOut:
    """Whether the project uses its stages beyond the default one, which decides when Project status is offered for them."""
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    return StageUsageOut(in_use=stages_in_use(db, project))


@router.get("/{project_id}/stages/{stage_id}/usage", response_model=StagePreviewOut)
def get_stage_usage_preview(
    project_id: UUID, stage_id: UUID, current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> StagePreviewOut:
    """What a stage holds and what deleting it would do: the requirements and change request proposals that target it
    (moved to `reassign_to` on delete), its component tracks and status schedule rows (removed with it) and its baselines
    (any baseline refuses the delete). Read only."""
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    return stage_usage_preview(db, project, _get_stage(db, project, stage_id))


@router.patch("/{project_id}/stages/{stage_id}", response_model=ProjectStageOut)
def rename_stage(
    project_id: UUID, stage_id: UUID, payload: ProjectStageUpdate,
    project: Project = Depends(require_project_manage), current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Renames a stage and, optionally, moves it to the start of another workflow or changes its owner. Only the fields
    sent change: a `name` left out keeps the name.

    A workflow change is refused unless the stage is still in an open status with no baseline: moving a
    locked or closed stage to another workflow's start would unlock it outside the change-request process.
    """
    stage = _get_stage(db, project, stage_id)
    if payload.name is not None:
        existing = db.scalar(
            select(ProjectStage.id).where(
                ProjectStage.project_id == project.id, ProjectStage.name == payload.name, ProjectStage.id != stage_id
            )
        )
        if existing is not None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "A stage with this name already exists.")
        stage.name = payload.name
    if payload.workflow_id is not None and payload.workflow_id != stage.workflow_id:
        workflow = _usable_workflow(db, project, payload.workflow_id)
        has_baseline = db.scalar(select(Baseline.id).where(Baseline.stage_id == stage.id)) is not None
        if has_baseline or phase_kind_of(db, stage) != StagePhaseKind.OPEN:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "A stage can change workflow only while it is in an open status and has no baseline."
            )
        stage.workflow_id = workflow.id
        stage.phase_id = start_phase(db, workflow.id).id
        log_event(db, entity_type="project_stage", entity_id=stage.id, action="workflow_changed",
                  actor_id=current_user.id, project_id=project.id, detail={"workflow": workflow.name})
    if "owner" in payload.model_fields_set:
        validate_principal(db, payload.owner, organization_id=project.organization_id, project_id=project.id, field="owner")
        for key, value in principal_columns("owner", payload.owner).items():
            setattr(stage, key, value)
        log_event(db, entity_type="project_stage", entity_id=stage.id, action="owner_changed", actor_id=current_user.id,
                  project_id=project.id, detail={"owner_type": payload.owner.type.value if payload.owner else None,
                                                 "owner_id": str(payload.owner.id) if payload.owner else None})
    if payload.name is not None:
        log_event(db, entity_type="project_stage", entity_id=stage.id, action="renamed",
                  actor_id=current_user.id, project_id=project.id)
    db.commit()
    db.refresh(stage)
    return _stage_out(db, stage)


@router.delete("/{project_id}/stages/{stage_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_stage(
    project_id: UUID, stage_id: UUID, reassign_to: UUID,
    project: Project = Depends(require_project_manage), current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Deletes a stage, first reassigning every requirement version and change-request proposal that targeted
    it to `reassign_to` (`RequirementVersion.target_stage_id` is mandatory).

    Refuses to delete a stage any approved baseline snapshots (C-G-10): a `Baseline` is an immutable record of
    what a stage's approved requirements looked like, and repointing it would rewrite what it means. A stage
    with no baseline history can be removed; archiving and renaming are always available. `reassign_to` must be
    a different, existing stage in the same project; a project's only stage cannot be deleted (a project always
    has at least one stage).
    """
    stage = db.get(ProjectStage, stage_id)
    if stage is None or stage.project_id != project.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Stage not found.")
    if reassign_to == stage_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "reassign_to must be a different stage.")
    target = db.get(ProjectStage, reassign_to)
    if target is None or target.project_id != project.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "reassign_to must be an existing stage in this project.")
    has_baseline = db.scalar(select(Baseline.id).where(Baseline.stage_id == stage_id)) is not None
    if has_baseline:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This stage has an approved baseline and can't be deleted — baselines are immutable history.",
        )
    db.execute(
        update(RequirementVersion)
        .where(RequirementVersion.target_stage_id == stage_id)
        .values(target_stage_id=reassign_to)
    )
    db.execute(
        update(ChangeRequestVersion)
        .where(ChangeRequestVersion.proposed_target_stage_id == stage_id)
        .values(proposed_target_stage_id=reassign_to)
    )
    if stage.is_current:
        target.is_current = True
    log_event(db, entity_type="project_stage", entity_id=stage_id, action="deleted",
              actor_id=current_user.id, project_id=project.id, detail={"reassigned_to": str(reassign_to)})
    db.delete(stage)
    db.commit()


@router.post("/{project_id}/stages/{stage_id}/transition", response_model=ProjectStageOut)
def transition_stage(
    project_id: UUID,
    stage_id: UUID,
    payload: StageTransitionRequest,
    project: Project = Depends(_manage_or_lock),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    channel: str = Depends(get_request_channel),
):
    """Moves a stage to another status of its own workflow.

    Moves are free in either direction; the status type decides what happens
    (`services.stage_workflows.move_stage`). Entering a locked status writes an
    immutable baseline (C-G-10), from which direct requirement edits are limited
    to change requests (C-G-12); entering a closed status completes the stage
    (C-P-02) and, with `cascade_to_requirements`, its approved requirements
    (C-P-03). Entering or leaving a locked status requires the project manager
    role (C-U-03 clarification), checked before the state so an unauthorised
    caller always gets a uniform 403 rather than a 409 that would leak the
    stage's current status. A holder of a role the project's approval policy names for requirements may make only the
    moves into or out of a locked status (`stage_workflows.may_lock_phases`); every other move needs the right to manage
    the project, and so does completing the stage's requirements (`cascade_to_requirements`).

    Through the MCP server (`channel == "mcp"`) a move that approves or completes (it enters a locked or a closed status,
    or leaves a locked one) also requires the project and its organisation to have enabled AI approval, and is audited
    "via MCP"; every other move is unaffected, and so is a UI/API call. The check follows the permission check, so a
    caller without the right still gets the uniform 403.
    """
    stage = _get_stage(db, project, stage_id)
    phase = db.get(StageWorkflowPhase, payload.phase_id)
    if phase is None or phase.workflow_id != stage.workflow_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "phase_id must be a status of the stage's workflow.")
    if not can_manage_project_settings(db, current_user, project) and (
        payload.cascade_to_requirements or not move_touches_locked_phase(db, stage.phase_id, phase)
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient project permissions.")
    if channel == "mcp" and move_needs_ai_approval(db, stage.phase_id, phase):
        require_ai_approvals_enabled(db, project)
    try:
        move_stage(
            db, project, stage, phase, current_user,
            actor_roles=get_effective_project_roles(db, current_user.id, project.id),
            cascade_to_requirements=payload.cascade_to_requirements, via="mcp" if channel == "mcp" else None,
        )
    except PermissionError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    except WorkflowConflict as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except BaselineRefused as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, refusal_detail(exc, db, project)) from exc
    _notify_stage_transition(db, project, stage, current_user.id)
    db.commit()
    db.refresh(stage)
    return _stage_out(db, stage)


@router.post("/{project_id}/stages/{stage_id}/review-deadline", response_model=ProjectStageOut)
def set_stage_review_deadline(
    project_id: UUID, stage_id: UUID, payload: StageReviewDeadlineSet,
    project: Project = Depends(require_project_manage), current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Sets (or clears) a stage's review-response deadline (C-R-05).

    Only meaningful while the stage is in a review status; the daily scheduler sweep
    (services/stages.py) auto-approves the stage once the deadline passes
    with no stakeholder rejection. Setting a new deadline clears any
    responses from a prior review cycle so they don't leak into this one.
    """
    stage = _get_stage(db, project, stage_id)
    if phase_kind_of(db, stage) != StagePhaseKind.REVIEW:
        raise HTTPException(status.HTTP_409_CONFLICT, "A review deadline can only be set while the stage is in a review status.")
    db.execute(delete(StageReviewResponse).where(StageReviewResponse.stage_id == stage.id))
    stage.review_deadline = payload.review_deadline
    stage.review_deadline_reminded_for = None
    log_event(db, entity_type="project_stage", entity_id=stage.id, action="review_deadline_set",
              actor_id=current_user.id, project_id=project.id,
              detail={"review_deadline": payload.review_deadline.isoformat() if payload.review_deadline else None})
    db.commit()
    db.refresh(stage)
    return _stage_out(db, stage)


@router.post("/{project_id}/stages/{stage_id}/review-response", response_model=StageReviewResponseOut)
def submit_stage_review_response(
    project_id: UUID, stage_id: UUID, payload: StageReviewResponseCreate,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
):
    """A stakeholder's response to a stage's review deadline (C-R-05)."""
    stage = db.get(ProjectStage, stage_id)
    if stage is None or stage.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Stage not found.")
    if phase_kind_of(db, stage) != StagePhaseKind.REVIEW or stage.review_deadline is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This stage has no open review deadline.")
    if ProjectRole.STAKEHOLDER not in get_effective_project_roles(db, current_user.id, project_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only stakeholders or managers may respond to a stage review.")

    existing = db.scalar(
        select(StageReviewResponse).where(StageReviewResponse.stage_id == stage.id, StageReviewResponse.user_id == current_user.id)
    )
    if existing is not None:
        existing.response = payload.response
        existing.comment = payload.comment
        existing.responded_at = datetime.now(UTC)
        response = existing
    else:
        response = StageReviewResponse(
            stage_id=stage.id, user_id=current_user.id, response=payload.response,
            comment=payload.comment, responded_at=datetime.now(UTC),
        )
        db.add(response)
    log_event(
        db, entity_type="project_stage", entity_id=stage.id, action="review_response_submitted",
        actor_id=current_user.id, project_id=project_id, detail={"response": str(getattr(payload.response, "value", payload.response))},
    )
    db.commit()
    db.refresh(response)
    return response


#: A phase kind's notification; a paused or archived phase announces nothing.
_STAGE_NOTIFICATION_TYPES = {
    StagePhaseKind.OPEN: NotificationType.STAGE_SCOPING,
    StagePhaseKind.REVIEW: NotificationType.STAGE_REVIEW,
    StagePhaseKind.LOCKED: NotificationType.STAGE_APPROVED,
    StagePhaseKind.CLOSED: NotificationType.STAGE_COMPLETED,
}


def _notify_stage_transition(db: Session, project: Project, stage: ProjectStage, actor_id: UUID) -> None:
    """Notifies all project members of stage transitions (C-N-01), including a newly created stage entering
    scoping.

    A new project's very first stage does not notify; it is created directly in `create_project`, never
    through this function, so every caller (`create_stage`, `transition_stage`) is a non-excluded case.

    `actor_id` is whoever created the stage or triggered the transition and is excluded from the broadcast.
    """
    phase = db.get(StageWorkflowPhase, stage.phase_id)
    notification_type = _STAGE_NOTIFICATION_TYPES.get(phase.kind) if phase is not None else None
    if phase is None or notification_type is None:
        return
    member_ids = get_project_member_user_ids(db, project.id)
    for user_id in member_ids:
        user = db.get(User, user_id)
        if user is not None:
            notify(
                db, user, notification_type=notification_type,
                title=f"{project.name}: {stage.name} is now {phase.name}",
                project_id=project.id, entity_type="project_stage", entity_id=str(stage.id),
                actor_id=actor_id,
            )
