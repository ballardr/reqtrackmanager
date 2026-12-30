"""
Module: services.stage_order

The order of a project's stages: moving one stage up, down or to a position.

Responsibilities:
- `list_stages_in_order`: the stages as the project shows them (`sort_order`, then `id`).
- `next_sort_order`: the value a new stage takes so it follows every existing one.
- `move_stage_order`: moves one stage and renumbers the sequence from 0 without gaps or repeats.

Design decisions:
- Renumbering the whole sequence on a move, rather than swapping two values, keeps the order well defined when earlier
  deletions left a gap or a repeated value; a swap of two equal values would change nothing.
- A move to a position is idempotent, so a retried request cannot move a stage a second time.
- Only the order changes: a stage's status, baselines, requirements and the current-stage marker are untouched.

Dependencies: `models.project`, `services.ordering`.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.project import ProjectStage
from app.schemas.project import OrderMove
from app.services.ordering import move_detail, target_index


def list_stages_in_order(db: Session, project_id: UUID) -> list[ProjectStage]:
    """The project's stages in display order.

    Args:
        db: Active database session.
        project_id: The project.

    Returns:
        The stages by `sort_order`, ties broken by `id` so the order is the same on every read.
    """
    return list(db.scalars(
        select(ProjectStage).where(ProjectStage.project_id == project_id).order_by(ProjectStage.sort_order, ProjectStage.id)
    ).all())


def next_sort_order(db: Session, project_id: UUID) -> int:
    """The `sort_order` that places a new stage after every existing one (0 for the first).

    Args:
        db: Active database session.
        project_id: The project.

    Returns:
        One more than the highest value in use, so a deleted stage never leaves two stages sharing a value.
    """
    highest = db.scalar(select(func.max(ProjectStage.sort_order)).where(ProjectStage.project_id == project_id))
    return 0 if highest is None else highest + 1


def move_stage_order(
    db: Session, project_id: UUID, stage_id: UUID, move: OrderMove,
) -> tuple[list[ProjectStage], dict[str, Any] | None]:
    """Moves a stage one place or to a position and renumbers the stages from 0.

    Moving past either end by direction leaves the order unchanged. The session is flushed, not committed.

    Args:
        db: Active database session.
        project_id: The project the stage belongs to.
        stage_id: The stage to move.
        move: One place `up` (earlier) or `down` (later), or the 1-based position the stage takes.

    Returns:
        The stages in their new order, and the audit detail of the move (`None` when the place did not change).

    Raises:
        HTTPException: 404 if the stage is not in the project; 400 if `position` is beyond the last stage.
    """
    stages = list_stages_in_order(db, project_id)
    current = next((i for i, stage in enumerate(stages) if stage.id == stage_id), None)
    if current is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Stage not found.")
    target = target_index(current, len(stages), move)
    stage = stages.pop(current)
    stages.insert(target, stage)
    for index, item in enumerate(stages):
        if item.sort_order != index:
            item.sort_order = index
    db.flush()
    return stages, move_detail(move, target) if target != current else None
