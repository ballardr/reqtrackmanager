"""
Module: routers.projects.stage_phase_plans

Phase schedule: every phase's expected range and actual dates for a project's stages and component tracks,
the expected range of one phase or of several of one holder's, and the project's reminder lead time
(`services.stage_phase_plans`).

Design decisions:
- Reading is for any project member; setting a range or the lead time is for those who manage the project.
- One response shape for the whole project, as the component tracks, so the screen reads it in one request.
- Several ranges are saved in one transaction, so a refused one leaves the whole schedule as it was.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models.project import Project, ProjectComponent, ProjectStage
from app.models.stage_workflow import StageWorkflowPhase
from app.models.user import User
from app.schemas.stage_workflow import (
    PhasePlanOut,
    PhasePlanSet,
    PhasePlansOut,
    PhaseRange,
    PhaseRangesSet,
    PhaseReminderSettingSet,
)
from app.services import stage_phase_plans as plans
from app.services.rbac import require_project_manage, require_project_view
from app.services.stage_workflows import WorkflowConflict

router = APIRouter(tags=["projects-phase-plans"])


def _plans_out(db: Session, project: Project) -> PhasePlansOut:
    """The lead time that applies and every stored plan row of the project."""
    days, inherited = plans.resolve_lead_days(db, project)
    return PhasePlansOut(
        lead_days=days, own_lead_days=project.phase_reminder_lead_days, inherited=inherited,
        plans=[
            PhasePlanOut(
                stage_id=r.stage_id, component_id=r.component_id, phase_id=r.phase_id, expected_from=r.expected_from,
                expected_to=r.expected_to, started_at=r.started_at, completed_at=r.completed_at,
            )
            for r in plans.project_plans(db, project)
        ],
    )


@router.get("/{project_id}/phase-plans", response_model=PhasePlansOut)
def get_phase_plans(
    project_id: UUID, current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> PhasePlansOut:
    """The project's status schedule and reminder lead time."""
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    return _plans_out(db, project)


def _holder(db: Session, project: Project, stage_id: UUID, component_id: UUID | None) -> tuple[ProjectStage, ProjectComponent | None]:
    """The project's stage and, when named, its component.

    Raises:
        HTTPException: 404 when either is not the project's.
    """
    stage = db.get(ProjectStage, stage_id)
    if stage is None or stage.project_id != project.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Stage not found.")
    if component_id is None:
        return stage, None
    component = db.get(ProjectComponent, component_id)
    if component is None or component.project_id != project.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Component not found.")
    return stage, component


def _set_range(
    db: Session, project: Project, stage: ProjectStage, component: ProjectComponent | None, user: User, wanted: PhaseRange,
) -> None:
    """Sets or clears one status's expected range (flushed, not committed; audited).

    Raises:
        HTTPException: 400 for a status outside the workflow that applies or a start after its end; 409 when the
            component's track cannot be scheduled.
    """
    phase = db.get(StageWorkflowPhase, wanted.phase_id)
    if phase is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "phase_id must be a status of the workflow that applies.")
    try:
        plans.set_plan(
            db, project, stage, phase, user, component=component,
            expected_from=wanted.expected_from, expected_to=wanted.expected_to,
        )
    except WorkflowConflict as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.put("/{project_id}/stages/{stage_id}/phase-plan", response_model=PhasePlansOut)
def set_phase_plan(
    stage_id: UUID, body: PhasePlanSet, project: Project = Depends(require_project_manage),
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> PhasePlansOut:
    """Sets or clears the expected range of one status of a stage, or of a component's track within it.

    Both dates empty clears the range (the actual dates are kept). The start must not be after the end.
    """
    stage, component = _holder(db, project, stage_id, body.component_id)
    _set_range(db, project, stage, component, current_user, PhaseRange(
        phase_id=body.phase_id, expected_from=body.expected_from, expected_to=body.expected_to,
    ))
    db.commit()
    return _plans_out(db, project)


@router.put("/{project_id}/stages/{stage_id}/phase-plans", response_model=PhasePlansOut)
def set_phase_plans(
    stage_id: UUID, body: PhaseRangesSet, project: Project = Depends(require_project_manage),
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> PhasePlansOut:
    """Sets or clears the expected ranges of several statuses of a stage, or of a component's track within it, at once.

    Each range follows the rules of the single-status call; if any is refused, none is saved. A status not listed keeps
    its range.
    """
    stage, component = _holder(db, project, stage_id, body.component_id)
    for wanted in body.ranges:
        _set_range(db, project, stage, component, current_user, wanted)
    db.commit()
    return _plans_out(db, project)


@router.put("/{project_id}/phase-reminder-settings", response_model=PhasePlansOut)
def set_phase_reminder_settings(
    body: PhaseReminderSettingSet, project: Project = Depends(require_project_manage),
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> PhasePlansOut:
    """Sets the days before a status's expected start that its reminder is sent, or `null` to follow the nearest ancestor."""
    plans.set_lead_days(db, project, body.lead_days, current_user.id)
    db.commit()
    return _plans_out(db, project)
