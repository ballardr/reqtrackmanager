"""
Module: routers.module_role_links

The settings that let the roles of one module also carry roles of another, for an organisation and for a project.

Responsibilities:
- Organisation: list the links it can use with its values (any member), set one (an organisation administrator).
- Project: list the links that can apply there with the value in effect and where it came from (any viewer), set the
  project's own value or clear it (whoever manages the project).

Design decisions:
- A change alters who holds a role, so it is refused to a personal access token, as granting a role is.
- A link whose modules are not in use is neither listed nor settable (404).

Dependencies: `services.role_links`, `services.rbac`.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, refuse_personal_access_token
from app.models.enums import OrgRole
from app.models.project import Project
from app.models.user import User
from app.modules.registry import ModuleRoleLinkDefinition, module_role
from app.schemas.module_role_links import (
    LinkedRoleOut,
    OrgModuleRoleLinkOut,
    OrgModuleRoleLinkSet,
    ProjectModuleRoleLinkOut,
    ProjectModuleRoleLinkSet,
)
from app.services import role_links
from app.services.lookups import project_or_404
from app.services.rbac import require_org_role, require_project_manage, require_project_view_or_manage

org_router = APIRouter(prefix="/api/v1/orgs/{organization_id}/module-role-links", tags=["module-role-links"])
project_router = APIRouter(prefix="/api/v1/projects/{project_id}/module-role-links", tags=["module-role-links"])

_ANY_ORG_ROLE = (OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR, OrgRole.MEMBER)


def _pairs(module_key: str, link: ModuleRoleLinkDefinition) -> list[LinkedRoleOut]:
    """The pairs of a link whose two roles are registered, with their display names."""
    found: list[LinkedRoleOut] = []
    for role_key, source_role_key in link.roles:
        role, source = module_role(module_key, role_key), module_role(link.source_module_key, source_role_key)
        if role is not None and source is not None:
            found.append(LinkedRoleOut(
                role_key=role_key, role_name=role.name, source_role_key=source_role_key, source_role_name=source.name,
            ))
    return found


def _org_out(db: Session, organization_id: UUID, module_key: str, link: ModuleRoleLinkDefinition) -> OrgModuleRoleLinkOut:
    """One link with the organisation's value."""
    state = role_links.resolve_organization(db, organization_id, module_key, link)
    return OrgModuleRoleLinkOut(
        module_key=module_key, link_key=link.key, name=link.name, description=link.description,
        source_module_key=link.source_module_key, source_label=link.source_label, roles=_pairs(module_key, link),
        enabled=state.enabled, source=state.source,
    )


def _project_out(db: Session, project: Project, module_key: str, link: ModuleRoleLinkDefinition) -> ProjectModuleRoleLinkOut:
    """One link with the value in effect in the project."""
    organisation = _org_out(db, project.organization_id, module_key, link)
    state = role_links.resolve(db, project.id, project.organization_id, module_key, link)
    return ProjectModuleRoleLinkOut(
        **organisation.model_dump(exclude={"enabled", "source"}), enabled=state.enabled, source=state.source,
        own_enabled=role_links.own_project_choice(db, project.id, module_key, link.key),
        organization_enabled=organisation.enabled,
    )


@org_router.get("", response_model=list[OrgModuleRoleLinkOut])
def list_org_role_links(
    organization_id: UUID, _user: User = Depends(require_org_role(*_ANY_ORG_ROLE)), db: Session = Depends(get_db),
) -> list[OrgModuleRoleLinkOut]:
    """The role links the organisation can use, with its value of each."""
    return [_org_out(db, organization_id, key, link) for key, link in role_links.links_of_organization(db, organization_id)]


@org_router.put(
    "/{module_key}/{link_key}", response_model=OrgModuleRoleLinkOut, dependencies=[Depends(refuse_personal_access_token)],
)
def set_org_role_link(
    organization_id: UUID, module_key: str, link_key: str, body: OrgModuleRoleLinkSet,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)), db: Session = Depends(get_db),
) -> OrgModuleRoleLinkOut:
    """Sets the organisation's value. It reaches every project with no choice of its own or of an ancestor.

    Raises:
        HTTPException: 404 when the organisation cannot use the link.
    """
    link = role_links.link_or_404(role_links.links_of_organization(db, organization_id), module_key, link_key)
    role_links.set_organization_link(db, organization_id, module_key, link, body.enabled, actor_id=current_user.id)
    db.commit()
    return _org_out(db, organization_id, module_key, link)


@project_router.get("", response_model=list[ProjectModuleRoleLinkOut])
def list_project_role_links(
    project_id: UUID, _user: User = Depends(require_project_view_or_manage), db: Session = Depends(get_db),
) -> list[ProjectModuleRoleLinkOut]:
    """The role links that can apply in the project, with the value in effect and the tier that set it."""
    project = project_or_404(db, project_id)
    return [_project_out(db, project, key, link) for key, link in role_links.links_of_project(db, project_id)]


@project_router.put(
    "/{module_key}/{link_key}", response_model=ProjectModuleRoleLinkOut,
    dependencies=[Depends(refuse_personal_access_token)],
)
def set_project_role_link(
    project_id: UUID, module_key: str, link_key: str, body: ProjectModuleRoleLinkSet,
    project: Project = Depends(require_project_manage), current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectModuleRoleLinkOut:
    """Sets the project's own value (`null` follows the nearest ancestor project, then the organisation).

    Raises:
        HTTPException: 404 when the link cannot apply in the project.
    """
    link = role_links.link_or_404(role_links.links_of_project(db, project_id), module_key, link_key)
    role_links.set_project_link(db, project, module_key, link, body.enabled, actor_id=current_user.id)
    db.commit()
    return _project_out(db, project, module_key, link)
