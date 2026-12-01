"""
Module: routers.project_definitions

A project's position on each kind of policy it can define for itself (`services.project_definitions`).

Responsibilities:
- Read, for any member who can view the project, whether the project may define each kind and whether it shares its
  own with child projects.
- Change the sharing of one kind, with the right that manages that kind.

Design decisions:
- Sharing decides which policy reaches child projects, so only a signed-in person changes it.

Dependencies: `services.project_definitions`, `services.rbac`.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import refuse_personal_access_token
from app.models.project import Project
from app.models.user import User
from app.modules.seams import ProjectDefinitionKind
from app.schemas.project_definition import DefinitionKindOut, DefinitionSharingSet, ProjectDefinitionsOut
from app.services import project_definitions
from app.services.lookups import project_or_404
from app.services.rbac import (
    can_manage_project_settings,
    get_effective_permissions,
    permission_satisfied,
    require_project_view,
)

router = APIRouter(prefix="/api/v1/projects/{project_id}/definition-control", tags=["project-definitions"])


def _may_share(db: Session, user: User, project: Project, held: set[str], kind: ProjectDefinitionKind) -> bool:
    """Whether the caller holds the right that manages the kind in the project."""
    if not kind.inheritable:
        return False
    if kind.share_permission is None:
        return can_manage_project_settings(db, user, project)
    return permission_satisfied(held, kind.share_permission)


def definitions_response(db: Session, project: Project, user: User) -> ProjectDefinitionsOut:
    """The project's position on every kind, as the caller may change it."""
    held = get_effective_permissions(db, user.id, project_id=project.id)
    return ProjectDefinitionsOut(
        controlled=project_definitions.controlled(db, project.organization_id),
        has_children=project_definitions.has_children(db, project.id),
        kinds=[
            DefinitionKindOut(
                kind=entry.kind.key, label=entry.kind.label, allowed=entry.restriction is None,
                decided_by=None if entry.restriction is None else entry.restriction.decided_by,
                inherits=entry.restriction is not None and entry.restriction.inherit,
                has_own=entry.has_own, shared=entry.shared, can_share=_may_share(db, user, project, held, entry.kind),
                inheritable=entry.kind.inheritable,
            )
            for entry in project_definitions.project_status(db, project)
        ],
    )


@router.get("", response_model=ProjectDefinitionsOut)
def get_project_definitions(
    project_id: UUID, current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> ProjectDefinitionsOut:
    """Whether the project may define each kind of policy, and whether it shares its own with child projects."""
    return definitions_response(db, project_or_404(db, project_id), current_user)


@router.put("/{kind}", response_model=ProjectDefinitionsOut, dependencies=[Depends(refuse_personal_access_token)])
def set_project_definition_sharing(
    project_id: UUID, kind: str, payload: DefinitionSharingSet,
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> ProjectDefinitionsOut:
    """Sets whether child projects that may not define their own inherit the project's rows of a kind."""
    project = project_or_404(db, project_id)
    found = project_definitions.get_kind(kind)
    held = get_effective_permissions(db, current_user.id, project_id=project.id)
    if not _may_share(db, current_user, project, held, found):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient project permissions.")
    project_definitions.set_shared(db, project=project, kind=kind, shared=payload.shared, actor_id=current_user.id)
    db.commit()
    return definitions_response(db, project, current_user)
