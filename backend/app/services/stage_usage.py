"""
Module: services.stage_usage

Whether a project makes use of its stages, so navigation offers the Project status page for its stages only where they have content.

Responsibilities:
- `stages_in_use`: true when the project goes beyond the single default stage every project is created with.
- `stage_usage_preview`: what one stage holds and whether deleting it would be refused, in six count statements.

Design decisions:
- Every project has one "Scoping" stage that cannot be deleted, so "has stages" never distinguishes; "in use" does
  (**Decided by: User**): more than one stage, or a stage past its first phase or with an owner, review deadline or
  completion, a scheduled phase, or component phases on.
- Read only and advisory (a navigation hint, not authorisation); the page stays reachable by address.

Dependencies: `stage_workflows`, `component_stages`, `stage_phase_plans`.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.change_request import ChangeRequestVersion
from app.models.project import Project, ProjectStage
from app.models.requirement import Baseline, RequirementVersion
from app.models.stage_workflow import ComponentStageState, StagePhasePlan
from app.schemas.stage_workflow import StagePreviewOut
from app.services import component_stages
from app.services.stage_workflows import start_phase


def stages_in_use(db: Session, project: Project) -> bool:
    """Whether `project` uses its stages beyond the default one.

    Args:
        db: The session (read only).
        project: The project.

    Returns:
        True if it has several stages, or a stage that moved on, has an owner, review deadline or completion, or any
        phase schedule row exists, or component phases are on.
    """
    # query-order-ok: only the count and an any-match are read
    stages = list(db.scalars(select(ProjectStage).where(ProjectStage.project_id == project.id)).all())
    if len(stages) > 1:
        return True
    for stage in stages:
        if (
            stage.phase_id != start_phase(db, stage.workflow_id).id
            or stage.owner_id is not None
            or stage.review_deadline is not None
            or stage.completed_at is not None
        ):
            return True
    if db.scalar(select(func.count()).select_from(StagePhasePlan).where(StagePhasePlan.project_id == project.id)):
        return True
    return component_stages.phases_enabled(db, project)


def stage_usage_preview(db: Session, project: Project, stage: ProjectStage) -> StagePreviewOut:
    """What `stage` holds and whether deleting it would be refused for a reason of the stage itself.

    Args:
        db: The session (read only).
        project: The project the stage belongs to.
        stage: The stage.

    Returns:
        The counts of its requirements (current versions that target it), change request proposals (distinct change
        requests with a version that proposes it), component tracks, status schedule rows and baselines, with
        `can_delete` false (and the reason) for a baseline or for the project's only stage.
    """
    requirements = db.scalar(
        select(func.count()).select_from(RequirementVersion)
        .where(RequirementVersion.target_stage_id == stage.id, RequirementVersion.valid_to.is_(None))
    ) or 0
    proposals = db.scalar(
        select(func.count(func.distinct(ChangeRequestVersion.change_request_id)))
        .where(ChangeRequestVersion.proposed_target_stage_id == stage.id)
    ) or 0
    tracks = db.scalar(select(func.count()).select_from(ComponentStageState).where(ComponentStageState.stage_id == stage.id)) or 0
    schedule = db.scalar(select(func.count()).select_from(StagePhasePlan).where(StagePhasePlan.stage_id == stage.id)) or 0
    baselines = db.scalar(select(func.count()).select_from(Baseline).where(Baseline.stage_id == stage.id)) or 0
    stage_count = db.scalar(select(func.count()).select_from(ProjectStage).where(ProjectStage.project_id == project.id)) or 0
    reason = None
    if baselines:
        reason = "The stage has an approved baseline; baselines are immutable history."
    elif stage_count < 2:
        reason = "A project always has at least one stage, so its only stage cannot be deleted."
    return StagePreviewOut(
        stage_id=stage.id, requirements=requirements, change_request_proposals=proposals, component_tracks=tracks,
        status_schedule_rows=schedule, baselines=baselines, can_delete=reason is None, delete_blocked_reason=reason,
    )
