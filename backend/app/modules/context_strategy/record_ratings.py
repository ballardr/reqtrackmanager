"""
Module: modules.context_strategy.record_ratings

Supplies the Pain Point rating text other modules' reports show beside a linked Pain Point.

Responsibilities:
- `pain_point_ratings`: the weighted-average score and rating band of each Pain Point under the project's default
  scoring model, as a short text such as `High (12.0)`.

Design decisions:
- A Pain Point with no scored rows has no entry, so a caller shows no rating rather than a zero.
- A project whose scoring scheme is unavailable yields no ratings; the caller degrades to "no rating".

Dependencies: `pain_point_scores` (scoring), `models.PainPoint`.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.modules.context_strategy.models import PainPoint
from app.modules.context_strategy.pain_point_scores import (
    RollupMethod,
    build_pain_point_scoring,
    load_scoring_context,
    resolve_model,
)


def pain_point_ratings(db: Session, project: Project, record_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
    """The rating text of each scored Pain Point of `project` among `record_ids`.

    Args:
        db: Database session (read only).
        project: The project the Pain Points belong to.
        record_ids: The Pain Points to rate.

    Returns:
        `{pain point id: "Band (score)"}` for each Pain Point with a score; a Pain Point of another project, or one
        with no scored row, is omitted.
    """
    pain_points = list(db.scalars(
        select(PainPoint).where(PainPoint.project_id == project.id, PainPoint.id.in_(record_ids))
        .order_by(PainPoint.unique_code, PainPoint.id)
    ))
    if not pain_points:
        return {}
    try:
        ctx = load_scoring_context(db, project)
        model = resolve_model(ctx, None)
    except HTTPException:
        return {}
    texts: dict[uuid.UUID, str] = {}
    for summary in build_pain_point_scoring(db, ctx, pain_points, model, RollupMethod.WEIGHTED_AVERAGE):
        score = summary.score
        if score is None:
            continue
        number = f"{float(score.raw):.1f}"
        texts[summary.pain_point_id] = f"{score.band.label} ({number})" if score.band else number
    return texts
