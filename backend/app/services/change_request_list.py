"""
Module: services.change_request_list

The change request list query, shared by the list endpoint (`routers.change_requests.core`) and the record
table (`services.record_tables_core`), so a filter added here reaches the page and the file together.

Responsibilities:
- Select a project's change requests by status, newest first (`query_change_requests`).
- Load each one's latest version in one query (`latest_versions`).
- Narrow by proposed target stage and free-text search (`narrow_change_requests`).

Design decisions:
- Tags and the nested-project scope are not applied here: the endpoint and the table engine already apply
  them generically (`TagFilter`, `ProjectScope`).
- Search matches what the list shows: the request's code, the proposed name, the reason, and the target
  requirement's code and current name (loaded in one batched query).

- Answer who may submit a change request (`may_submit_change_request`), the one check the create endpoint and the record
  table's `can_create` (so the Links panel's "Create new") both use.

Dependencies: `models.change_request`, `models.requirement`, `models.project`, `services.rbac`.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.change_request import ChangeRequest, ChangeRequestVersion
from app.models.enums import ChangeRequestStatus, ProjectRole
from app.models.project import Project
from app.models.requirement import Requirement, RequirementVersion
from app.models.user import User
from app.services.rbac import get_effective_project_roles

#: The statuses `active_only` keeps: everything not yet decided or withdrawn.
ACTIVE_STATUSES = (ChangeRequestStatus.DRAFT, ChangeRequestStatus.SUBMITTED, ChangeRequestStatus.UNDER_REVIEW)

#: The roles that may always submit a change request (and comment on one); a plain member may too when the project
#: allows member submission.
CAN_SUBMIT_ROLES = (ProjectRole.PROJECT_MANAGER, ProjectRole.PROJECT_ADMINISTRATOR, ProjectRole.STAKEHOLDER)


def may_submit_change_request(db: Session, user: User, project: Project) -> bool:
    """Whether `user` may create a change request in `project`.

    A project manager, project administrator or stakeholder always may; a plain member may when the project has
    enabled member change-request submission. Commenting on a request still needs a `CAN_SUBMIT_ROLES` role.

    Args:
        db: Active session (read only).
        user: The person asking.
        project: The project the request would be created in.

    Returns:
        True when the create endpoint would accept the person.
    """
    roles = get_effective_project_roles(db, user.id, project.id)
    allowed = set(CAN_SUBMIT_ROLES)
    if project.allow_member_change_requests:
        allowed.add(ProjectRole.MEMBER)
    return bool(roles & allowed)


def count_change_requests(db: Session, project_id: uuid.UUID) -> int:
    """How many change requests the project has, before any filter.

    Args:
        db: Active session (read only).
        project_id: The project.

    Returns:
        The count.
    """
    return db.scalar(select(func.count()).select_from(ChangeRequest).where(ChangeRequest.project_id == project_id)) or 0


def query_change_requests(
    db: Session, project_id: uuid.UUID, *, cr_status: ChangeRequestStatus | None = None, active_only: bool = False,
) -> list[ChangeRequest]:
    """A project's change requests, newest first, optionally narrowed by status.

    Args:
        db: Active session (read only).
        project_id: The project.
        cr_status: Keep only this status. Wins over `active_only`: an explicit status is more specific.
        active_only: Keep only draft, submitted and in-review requests.

    Returns:
        The change requests; the creation time then id order makes `limit`/`offset` pages stable.
    """
    query = select(ChangeRequest).where(ChangeRequest.project_id == project_id)
    if cr_status:
        query = query.where(ChangeRequest.status == cr_status)
    elif active_only:
        query = query.where(ChangeRequest.status.in_(ACTIVE_STATUSES))
    return list(db.scalars(query.order_by(ChangeRequest.created_at.desc(), ChangeRequest.id.desc())).all())


def latest_versions(db: Session, change_requests: Sequence[ChangeRequest]) -> dict[uuid.UUID, ChangeRequestVersion]:
    """Each change request's most recent version, in one query.

    Args:
        db: Active session (read only).
        change_requests: The requests.

    Returns:
        `{change request id: latest version}`.
    """
    ids = [cr.id for cr in change_requests]
    if not ids:
        return {}
    latest_number = (
        select(ChangeRequestVersion.change_request_id.label("cr_id"), func.max(ChangeRequestVersion.version_number).label("n"))
        .where(ChangeRequestVersion.change_request_id.in_(ids))
        .group_by(ChangeRequestVersion.change_request_id)
        .subquery()
    )
    rows = db.scalars(
        select(ChangeRequestVersion)
        .join(
            latest_number,
            (latest_number.c.cr_id == ChangeRequestVersion.change_request_id)
            & (latest_number.c.n == ChangeRequestVersion.version_number),
        )
        .options(selectinload(ChangeRequestVersion.proposed_links))
    ).all()
    return {version.change_request_id: version for version in rows}


def narrow_change_requests(
    db: Session, change_requests: Sequence[ChangeRequest], *, target_stage_id: uuid.UUID | None = None, search: str | None = None,
) -> list[tuple[ChangeRequest, ChangeRequestVersion]]:
    """Pairs each request with its latest version, keeping those that match the stage and the search.

    Args:
        db: Active session (read only).
        change_requests: The requests, already narrowed by status (and tags).
        target_stage_id: Keep only requests proposing this target stage.
        search: Case-insensitive substring over the code, proposed name, reason, and the target requirement's
            code and name.

    Returns:
        `(request, latest version)` pairs in the order given.
    """
    versions = latest_versions(db, change_requests)
    needle = search.strip().lower() if search and search.strip() else None
    requirement_text: dict[uuid.UUID, str] = {}
    if needle:
        requirement_ids = {cr.requirement_id for cr in change_requests if cr.requirement_id}
        if requirement_ids:
            for requirement_id, code, name in db.execute(  # query-order-ok: fills a dict keyed by id
                select(Requirement.id, Requirement.unique_code, RequirementVersion.name)
                .join(RequirementVersion, RequirementVersion.requirement_id == Requirement.id)
                .where(Requirement.id.in_(requirement_ids), RequirementVersion.valid_to.is_(None))
            ).all():
                requirement_text[requirement_id] = f"{code} {name}".lower()
    kept: list[tuple[ChangeRequest, ChangeRequestVersion]] = []
    for cr in change_requests:
        version = versions[cr.id]
        if target_stage_id and version.proposed_target_stage_id != target_stage_id:
            continue
        if needle:
            haystack = " ".join(filter(None, [
                cr.unique_code.lower(), (version.proposed_name or "").lower(), (version.reason or "").lower(),
                requirement_text.get(cr.requirement_id, "") if cr.requirement_id else "",
            ]))
            if needle not in haystack:
                continue
        kept.append((cr, version))
    return kept
