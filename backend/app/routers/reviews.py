"""
Module: routers.reviews

The user-basis requirement review-due listing (C-R-09/C-R-10) — the
project-basis equivalent lives under routers/requirements.py's existing
`/api/v1/projects/{project_id}/requirements` prefix; this one spans every
project the caller has any role on, so it gets its own small top-level
`/api/v1/me` router instead.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models.project import Project, ProjectComponent
from app.models.requirement import Requirement, RequirementVersion
from app.models.user import User
from app.schemas.requirement import RequirementDueForReviewOut
from app.services.list_sort import ListSort, list_sort, order_records
from app.services.principals import label_of
from app.services.rbac import restrict_to_session_scope
from app.services.reviews import get_due_reviews_for_user, reviewer_labels

router = APIRouter(prefix="/api/v1/me", tags=["me"])


def _ordered(
    db: Session, due: list[tuple[RequirementVersion, Requirement]], sort_by: ListSort,
) -> list[tuple[RequirementVersion, Requirement]]:
    """The due reviews in the order asked for, equal values by review date.

    Args:
        db: The database session.
        due: The current version and requirement of each due review, the earliest review date first.
        sort_by: The requested sort; a key other than the list's columns leaves the order as it is.
    """
    names: dict[UUID, str] = {}
    if sort_by.key == "project":
        project_ids = {req.project_id for _, req in due}
        names = dict(db.execute(select(Project.id, Project.name).where(Project.id.in_(project_ids)).order_by(Project.id)).tuples().all())
    values: dict[str, Callable[[tuple[RequirementVersion, Requirement]], Any]] = {
        "code": lambda row: row[1].unique_code,
        "name": lambda row: row[0].name,
        "project": lambda row: names.get(row[1].project_id),
        "review_date": lambda row: row[0].review_date,
    }
    value_of = values.get(sort_by.key or "")
    if value_of is None:
        return due
    return order_records(
        due, value_of, descending=sort_by.descending, id_of=lambda row: str(row[1].id), tie_of=lambda row: row[0].review_date,
    )


@router.get("/reviews/due", response_model=list[RequirementDueForReviewOut])
def list_my_due_reviews(
    response: Response,
    limit: int | None = Query(None, ge=1),
    offset: int = Query(0, ge=0),
    sort_by: ListSort = Depends(list_sort),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Requirements assigned to the current user as reviewer, due/overdue,
    across every project (C-R-09, filtered per C-R-10's assignment).

    Unlike the project-scoped equivalent, this spans every project the
    caller has any role on, so each row also carries `project_name` — see
    `RequirementDueForReviewOut`. `limit`/`offset` (U-P-06) are optional,
    same contract as `list_requirements`: omitting both returns everything.
    `sort` takes `code`, `name`, `project` or `review_date`; without a known key
    the earliest review date is first.
    """
    due = [(version, req) for version, req in get_due_reviews_for_user(db, current_user.id) if version.review_date is not None]
    # A Personal access token or module frame reaches only the projects it is scoped to.
    reachable = restrict_to_session_scope(db, {req.project_id for _, req in due})
    due = [(version, req) for version, req in due if req.project_id in reachable]
    response.headers["X-Total-Count"] = str(len(due))
    due = _ordered(db, due, sort_by)
    # Page first, so the lookups below read only the rows returned: the navigation asks for `limit=1` on every
    # session to learn whether anything is due, and must not pay for labelling the whole list.
    if limit is not None:
        due = due[offset:offset + limit]
    reviewers = reviewer_labels(db, [version for version, _ in due])
    component_ids = {req.component_id for _, req in due}
    component_names = (
        dict(db.execute(select(ProjectComponent.id, ProjectComponent.name).where(ProjectComponent.id.in_(component_ids))).tuples().all())
        if component_ids
        else {}
    )
    project_ids = {req.project_id for _, req in due}
    project_rows = (
        db.execute(select(Project.id, Project.name, Project.code).where(Project.id.in_(project_ids))).all()
        if project_ids
        else []
    )
    project_names = {pid: name for pid, name, _ in project_rows}
    project_codes = {pid: code for pid, _, code in project_rows}
    return [
        RequirementDueForReviewOut(
            requirement_id=req.id, project_id=req.project_id, project_name=project_names.get(req.project_id),
            project_code=project_codes.get(req.project_id),
            unique_code=req.unique_code, name=version.name, review_date=version.review_date,
            reviewer=label_of(reviewers, version.reviewer_type, version.reviewer_id),
            component_id=req.component_id, component_name=component_names.get(req.component_id, ""),
        )
        for version, req in due
        if version.review_date is not None
    ]
