"""
Module: routers.member_role_visibility

Who may see members' effective roles, and the read-only member list that setting governs.

Responsibilities:
- Project: read the effective setting with what it means for the caller (any viewer), set the project's own value (a
  project manager, never a personal access token), and list members with roles (managers always; other viewers only while
  the setting is `members`, else 403).
- Organisation: read the default and enforcement (any member), set them (an organisation administrator).

Design decisions:
- The list carries names, handles and effective roles only: no email address and no grant history, which stay with the
  managers' `effective-members` screen. Group roles and members are not governed here (`GET /projects/{id}/groups`).
- One rule serves the screen, the API and the MCP server: the MCP server calls this API with the caller's own token.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, refuse_personal_access_token
from app.models.enums import OrgRole
from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.schemas.member_role_visibility import (
    MemberRoleOut,
    MemberRoleVisibilityOut,
    OrgMemberRoleVisibilityOut,
    OrgMemberVisibilitySet,
    ProjectMemberVisibilitySet,
)
from app.services import member_role_visibility as visibility
from app.services.lookups import project_or_404
from app.services.rbac import (
    can_manage_project_settings,
    require_org_role,
    require_project_manage,
    require_project_view_or_manage,
)

project_router = APIRouter(prefix="/api/v1/projects/{project_id}", tags=["member-role-visibility"])
org_router = APIRouter(prefix="/api/v1/orgs/{organization_id}/member-role-visibility", tags=["member-role-visibility"])

_ANY_ORG_ROLE = (OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR, OrgRole.MEMBER)
_org_admin = require_org_role(OrgRole.ORG_ADMIN)


def _settings_out(db: Session, project: Project, user: User) -> MemberRoleVisibilityOut:
    """The project's effective setting, its own value and what it allows `user`."""
    resolved = visibility.resolve(db, project)
    organisation = db.get(Organization, project.organization_id)
    can_manage = can_manage_project_settings(db, user, project)
    return MemberRoleVisibilityOut(
        visibility=resolved.visibility, source=resolved.source, enforced=resolved.enforced,
        own_visibility=visibility.known(project.member_role_visibility),
        organization_visibility=visibility.organisation_value(organisation),
        has_parent=project.parent_project_id is not None, can_manage=can_manage,
        can_see_roles=can_manage or resolved.visibility == visibility.VISIBILITY_MEMBERS,
    )


@project_router.get("/member-role-visibility", response_model=MemberRoleVisibilityOut)
def get_project_visibility(
    project_id: UUID, current_user: User = Depends(require_project_view_or_manage), db: Session = Depends(get_db),
) -> MemberRoleVisibilityOut:
    """The effective setting, where it came from, and whether the caller may manage the project and see members' roles."""
    return _settings_out(db, project_or_404(db, project_id), current_user)


@project_router.put(
    "/member-role-visibility", response_model=MemberRoleVisibilityOut, dependencies=[Depends(refuse_personal_access_token)],
)
def set_project_visibility(
    project_id: UUID, body: ProjectMemberVisibilitySet, project: Project = Depends(require_project_manage),
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> MemberRoleVisibilityOut:
    """Sets the project's own value (`null` follows the nearest ancestor project, else the organisation)."""
    visibility.set_project_value(db, project, body.visibility, actor_id=current_user.id)
    db.commit()
    return _settings_out(db, project, current_user)


@project_router.get("/member-roles", response_model=list[MemberRoleOut])
def list_member_roles(
    project_id: UUID,
    response: Response,
    search: str | None = None,
    limit: int | None = Query(None, ge=1),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_project_view_or_manage),
    db: Session = Depends(get_db),
) -> list[MemberRoleOut]:
    """The project's members with their effective project and module roles: name, handle and roles only.

    Allowed for those who manage the project's settings and, while the setting is `members`, for every viewer.
    `search` is a case-insensitive name or handle fragment; `limit`/`offset` page the result, and the total before paging is
    returned in `X-Total-Count`.

    Raises:
        HTTPException: 403 when the setting limits the list to project managers and the caller is not one.
    """
    project = project_or_404(db, project_id)
    if not visibility.caller_may_see(db, current_user, project):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only project managers can see the roles of this project's members.")
    rows = visibility.member_roles(db, project, search=search)
    response.headers["X-Total-Count"] = str(len(rows))
    if limit is not None:
        rows = rows[offset:offset + limit]
    return [
        MemberRoleOut(
            user_id=row.user_id, display_name=row.display_name, handle=row.handle, is_service_account=row.is_service_account,
            effective_role=row.effective_role, roles=row.roles, module_roles=row.module_roles,
        )
        for row in rows
    ]


def _org_out(organisation: Organization) -> OrgMemberRoleVisibilityOut:
    """The organisation's two settings as the API returns them."""
    return OrgMemberRoleVisibilityOut(
        visibility=visibility.organisation_value(organisation),
        enforced=organisation.member_role_visibility_enforced,
    )


def _org_or_404(db: Session, organization_id: UUID) -> Organization:
    """The organisation, or 404."""
    organisation = db.get(Organization, organization_id)
    if organisation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    return organisation


@org_router.get("", response_model=OrgMemberRoleVisibilityOut)
def get_org_visibility(
    organization_id: UUID, current_user: User = Depends(require_org_role(*_ANY_ORG_ROLE)), db: Session = Depends(get_db),
) -> OrgMemberRoleVisibilityOut:
    """The organisation's default, and whether it is enforced on every project."""
    return _org_out(_org_or_404(db, organization_id))


@org_router.put("", response_model=OrgMemberRoleVisibilityOut, dependencies=[Depends(refuse_personal_access_token)])
def set_org_visibility(
    organization_id: UUID, body: OrgMemberVisibilitySet, current_user: User = Depends(_org_admin), db: Session = Depends(get_db),
) -> OrgMemberRoleVisibilityOut:
    """Sets the organisation's default; enforcing it (only `managers` can be) limits every project."""
    organisation = _org_or_404(db, organization_id)
    visibility.set_organization_value(db, organisation, body.visibility, body.enforced, actor_id=current_user.id)
    db.commit()
    return _org_out(organisation)
