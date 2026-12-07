"""
Module: routers.people_lookup

Lookups of people and groups for a caller that fills a person field without a picker (an AI client): who the caller is, which
users and groups a record of a project accepts, and a project's members with its groups. The rules live in
`services.people_lookup`.

Access: an organisation member for the caller's own identity; a viewer of the project for the other two. A token limited to
projects reaches the project routes only for those projects. No response carries an email address.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.enums import OrgRole
from app.models.user import User
from app.schemas.people_lookup import AssigneeOut, CurrentPersonOut, ProjectDirectoryOut
from app.services import people_lookup
from app.services.lookups import project_or_404
from app.services.rbac import require_org_role, require_project_view_or_manage

org_router = APIRouter(prefix="/api/v1/orgs/{organization_id}/people", tags=["people-lookup"])
project_router = APIRouter(prefix="/api/v1/projects/{project_id}/people", tags=["people-lookup"])

_ANY_ORG_ROLE = (OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR, OrgRole.MEMBER)


@org_router.get("/me", response_model=CurrentPersonOut)
def get_current_person(
    organization_id: UUID, current_user: User = Depends(require_org_role(*_ANY_ORG_ROLE)), db: Session = Depends(get_db),
) -> CurrentPersonOut:
    """The caller's identifier, display name and handle in the organisation."""
    return people_lookup.current_person(db, organization_id, current_user)


@project_router.get("/assignees", response_model=list[AssigneeOut])
def find_assignees(
    project_id: UUID,
    q: str | None = Query(None, description="A fragment of a name, a handle or an email address."),
    limit: int = Query(people_lookup.DEFAULT_ASSIGNEE_LIMIT, ge=1, le=people_lookup.MAX_ASSIGNEE_LIMIT),
    current_user: User = Depends(require_project_view_or_manage),
    db: Session = Depends(get_db),
) -> list[AssigneeOut]:
    """The users, organisation groups and project groups a record of the project accepts as an owner, assignee or decision
    maker, filtered by `q`. Users come first, then organisation groups, then project groups; each kind returns at most
    `limit`. The roles of a person in the project are included only when the project lets the caller read them."""
    project = project_or_404(db, project_id)
    return people_lookup.find_assignees(db, current_user, project, search=q, limit=limit)


@project_router.get("", response_model=ProjectDirectoryOut)
def get_project_directory(
    project_id: UUID,
    q: str | None = Query(None, description="A fragment of a member's name or handle."),
    limit: int | None = Query(None, ge=1, le=500),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_project_view_or_manage),
    db: Session = Depends(get_db),
) -> ProjectDirectoryOut:
    """The project's members with their effective roles, and its groups with their members. The member list is left out
    (`members_withheld`) when the project limits it to project managers and the caller is not one; the groups are always
    included."""
    project = project_or_404(db, project_id)
    return people_lookup.project_directory(db, current_user, project, search=q, limit=limit, offset=offset)
