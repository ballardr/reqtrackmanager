"""
Module: routers.record_subscriptions

The generic subscription API under `/projects/{project_id}/artefacts/{artefact_type}/{record_id}`, for every
registered record type (core and module): whether the caller follows the record, following and unfollowing it, and
the users and groups that watch it.

Authorisation: any project member who can open the record may follow and unfollow it and read the watchers (a record
the caller cannot open is a 404, never a 403, as for the Links panel and the comments); adding or removing another
principal as a watcher needs project-settings management, as for a requirement.

A watcher is told of the record's new comments (`services.record_notices`); a person's first comment subscribes them.
The requirement and change request routes (`routers.requirements.subscriptions`,
`routers.change_requests.subscriptions`) keep their own addresses over the same service.

A record the organisation owns (an organisation-level Strategy, Persona ...) has no project, so the same routes exist
under `/orgs/{organization_id}/artefacts/{artefact_type}/{record_id}`: any member of the organisation whose record
module is on may follow and unfollow it (the rule the notice sender applies), and an organisation administrator adds and
removes other watchers (users of the organisation and its groups, never a project group).
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models.enums import OrgRole, PrincipalType
from app.models.project import Project
from app.models.user import User
from app.modules.registry import get_organization_artefact_summary
from app.schemas.principal import PrincipalOut, PrincipalRef, WatcherCreate
from app.schemas.record_subscription import RecordSubscriptionOut
from app.services import engagement
from app.services.link_graph import ArtefactResolver
from app.services.lookups import project_or_404
from app.services.rbac import (
    can_manage_project_settings,
    is_org_admin,
    require_org_role,
    require_project_manage,
    require_project_view,
)
from app.services.tags import require_visible_record

router = APIRouter(
    prefix="/api/v1/projects/{project_id}/artefacts/{artefact_type}/{record_id}", tags=["record-subscriptions"],
)


def _open(
    db: Session, project: Project, user: User, artefact_type: str, record_id: UUID,
) -> UUID | None:
    """The record's owning project id (`None` for an organisation-owned record) when `user` may open it from
    `project`.

    Raises:
        HTTPException: 404 when the type is unregistered or the record is not visible here.
    """
    resolver = ArtefactResolver(db, project, user.id)
    return require_visible_record(resolver, project, artefact_type, record_id)


@router.get("/subscription", response_model=RecordSubscriptionOut)
def get_record_subscription(
    project_id: UUID, artefact_type: str, record_id: UUID, current_user: User = Depends(require_project_view),
    db: Session = Depends(get_db),
) -> RecordSubscriptionOut:
    """Whether the caller follows the record, and whether they may add and remove other watchers."""
    project = project_or_404(db, project_id)
    _open(db, project, current_user, artefact_type, record_id)
    return RecordSubscriptionOut(
        subscribed=engagement.is_subscribed(db, current_user.id, artefact_type, record_id),
        can_manage_watchers=can_manage_project_settings(db, current_user, project),
        organization_id=project.organization_id,
    )


@router.put("/subscription", status_code=status.HTTP_204_NO_CONTENT)
def subscribe_to_record(
    project_id: UUID, artefact_type: str, record_id: UUID, current_user: User = Depends(require_project_view),
    db: Session = Depends(get_db),
) -> None:
    """Makes the caller follow the record (idempotent)."""
    project = project_or_404(db, project_id)
    owner = _open(db, project, current_user, artefact_type, record_id)
    engagement.subscribe(
        db, current_user.id, artefact_type, record_id,
        project_id=owner, organization_id=None if owner else project.organization_id,
    )


@router.delete("/subscription", status_code=status.HTTP_204_NO_CONTENT)
def unsubscribe_from_record(
    project_id: UUID, artefact_type: str, record_id: UUID, current_user: User = Depends(require_project_view),
    db: Session = Depends(get_db),
) -> None:
    """Stops the caller following the record (a no-op when they did not)."""
    project = project_or_404(db, project_id)
    _open(db, project, current_user, artefact_type, record_id)
    engagement.unsubscribe(db, current_user.id, artefact_type, record_id)


@router.get("/watchers", response_model=list[PrincipalOut])
def list_record_watchers(
    project_id: UUID, artefact_type: str, record_id: UUID, current_user: User = Depends(require_project_view),
    db: Session = Depends(get_db),
) -> list[PrincipalOut]:
    """The users and groups watching the record: each user, and each group member who can view the project, is told
    of its comments."""
    project = project_or_404(db, project_id)
    _open(db, project, current_user, artefact_type, record_id)
    return engagement.watching_out(db, artefact_type, record_id)


@router.post("/watchers", response_model=list[PrincipalOut], status_code=status.HTTP_201_CREATED)
def add_record_watcher(
    project_id: UUID, artefact_type: str, record_id: UUID, payload: WatcherCreate,
    current_user: User = Depends(get_current_user), project: Project = Depends(require_project_manage),
    db: Session = Depends(get_db),
) -> list[PrincipalOut]:
    """Adds a user or group as a watcher (project managers and administrators). Returns the watchers."""
    owner = _open(db, project, current_user, artefact_type, record_id)
    return engagement.add_watching(
        db, project, artefact_type, record_id, payload.principal, current_user, owner_project_id=owner,
    )


@router.delete("/watchers/{watcher_type}/{watcher_id}", response_model=list[PrincipalOut])
def remove_record_watcher(
    project_id: UUID, artefact_type: str, record_id: UUID, watcher_type: PrincipalType, watcher_id: UUID,
    current_user: User = Depends(get_current_user), project: Project = Depends(require_project_manage),
    db: Session = Depends(get_db),
) -> list[PrincipalOut]:
    """Stops a user or group watching the record. Returns the remaining watchers."""
    _open(db, project, current_user, artefact_type, record_id)
    return engagement.remove_watching(
        db, project, artefact_type, record_id, PrincipalRef(type=watcher_type, id=watcher_id), current_user,
    )


org_router = APIRouter(
    prefix="/api/v1/orgs/{organization_id}/artefacts/{artefact_type}/{record_id}", tags=["record-subscriptions"],
)

_ANY_ORG_MEMBER = require_org_role(OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR, OrgRole.MEMBER)
_ORG_ADMIN = require_org_role(OrgRole.ORG_ADMIN)


def _open_organization_record(db: Session, organization_id: UUID, artefact_type: str, record_id: UUID) -> None:
    """Checks that the organisation owns the record and has its module on.

    Raises:
        HTTPException: 404 when the type is unregistered, the module is off, the record does not exist or another
            organisation (or a project) owns it.
    """
    if get_organization_artefact_summary(db, organization_id, artefact_type, record_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Artefact not found.")


@org_router.get("/subscription", response_model=RecordSubscriptionOut)
def get_organization_record_subscription(
    organization_id: UUID, artefact_type: str, record_id: UUID, current_user: User = Depends(_ANY_ORG_MEMBER),
    db: Session = Depends(get_db),
) -> RecordSubscriptionOut:
    """Whether the caller follows the organisation's record, and whether they may add and remove other watchers."""
    _open_organization_record(db, organization_id, artefact_type, record_id)
    return RecordSubscriptionOut(
        subscribed=engagement.is_subscribed(db, current_user.id, artefact_type, record_id),
        can_manage_watchers=is_org_admin(db, current_user.id, organization_id),
        organization_id=organization_id,
    )


@org_router.put("/subscription", status_code=status.HTTP_204_NO_CONTENT)
def subscribe_to_organization_record(
    organization_id: UUID, artefact_type: str, record_id: UUID, current_user: User = Depends(_ANY_ORG_MEMBER),
    db: Session = Depends(get_db),
) -> None:
    """Makes the caller follow the organisation's record (idempotent)."""
    _open_organization_record(db, organization_id, artefact_type, record_id)
    engagement.subscribe(db, current_user.id, artefact_type, record_id, organization_id=organization_id)


@org_router.delete("/subscription", status_code=status.HTTP_204_NO_CONTENT)
def unsubscribe_from_organization_record(
    organization_id: UUID, artefact_type: str, record_id: UUID, current_user: User = Depends(_ANY_ORG_MEMBER),
    db: Session = Depends(get_db),
) -> None:
    """Stops the caller following the organisation's record (a no-op when they did not)."""
    _open_organization_record(db, organization_id, artefact_type, record_id)
    engagement.unsubscribe(db, current_user.id, artefact_type, record_id)


@org_router.get("/watchers", response_model=list[PrincipalOut])
def list_organization_record_watchers(
    organization_id: UUID, artefact_type: str, record_id: UUID, current_user: User = Depends(_ANY_ORG_MEMBER),
    db: Session = Depends(get_db),
) -> list[PrincipalOut]:
    """The users and groups watching the organisation's record."""
    _open_organization_record(db, organization_id, artefact_type, record_id)
    return engagement.watching_out(db, artefact_type, record_id)


@org_router.post("/watchers", response_model=list[PrincipalOut], status_code=status.HTTP_201_CREATED)
def add_organization_record_watcher(
    organization_id: UUID, artefact_type: str, record_id: UUID, payload: WatcherCreate,
    current_user: User = Depends(_ORG_ADMIN), db: Session = Depends(get_db),
) -> list[PrincipalOut]:
    """Adds a user or group of the organisation as a watcher (organisation administrators). Returns the watchers."""
    _open_organization_record(db, organization_id, artefact_type, record_id)
    return engagement.add_organization_watching(
        db, organization_id, artefact_type, record_id, payload.principal, current_user,
    )


@org_router.delete("/watchers/{watcher_type}/{watcher_id}", response_model=list[PrincipalOut])
def remove_organization_record_watcher(
    organization_id: UUID, artefact_type: str, record_id: UUID, watcher_type: PrincipalType, watcher_id: UUID,
    current_user: User = Depends(_ORG_ADMIN), db: Session = Depends(get_db),
) -> list[PrincipalOut]:
    """Stops a user or group watching the organisation's record. Returns the remaining watchers."""
    _open_organization_record(db, organization_id, artefact_type, record_id)
    return engagement.remove_organization_watching(
        db, organization_id, artefact_type, record_id, PrincipalRef(type=watcher_type, id=watcher_id), current_user,
    )
