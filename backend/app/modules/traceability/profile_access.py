"""
Module: modules.traceability.profile_access

Who may manage a governance profile through the organisation-prefixed profile routes: the organisation's governance
managers for an organisation profile, and the governance managers of the owning project for a project's profile.

Responsibilities:
- `profile_manager`: a dependency factory that reads the organisation and the profile named in the path and applies the
  matching permission, so the same route serves both owners.
- `require_may_write`, `authority` and `announce`: the checks and the notice every route that changes a profile makes, so
  the organisation's and a project's profile routes behave alike.

Design decisions:
- A project's profile is managed only through the owning project's permission; an organisation governance manager holds
  no right over it (the organisation controls projects' profiles through `definition_control`), and a project manager
  holds none over the organisation's.
- The project check is `require_permission`'s own, run against the owning project, so a token's project scope, the
  organisation's two-factor rule and the reading-terms gate apply exactly as on a project route. A request that names a
  profile of another organisation, or none, takes the organisation check, so what exists is never disclosed.

Dependencies: `modules.traceability.models`, `profiles`, `profile_resolution`, `services.rbac`, `services.managed_grants`, `deps`.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models.project import Project
from app.models.user import User
from app.modules.traceability import profile_resolution, profiles
from app.modules.traceability.models import GovernanceProfile
from app.services import managed_grants
from app.services.rbac import require_permission


def _owner_request(request: Request, project_id: UUID) -> Request:
    """A request equal to `request` whose path parameters name the project, for `require_permission` to resolve. It shares
    the original's state, so what an earlier dependency recorded (a token's scope) still applies."""
    _ = request.state  # creates the shared state object before the scope is copied
    return Request({**request.scope, "path_params": {"project_id": project_id}}, request.receive)


def profile_manager(org_permission: str, project_permission: str) -> Callable[..., User]:
    """The dependency that lets the right person manage the profile in the route's path.

    Args:
        org_permission: The organisation permission that manages an organisation profile (and routes with no profile).
        project_permission: The project permission that manages a project's profile.

    Returns:
        A dependency returning the signed-in user; it raises 403 when they lack the permission.
    """
    org_check = require_permission(org_permission)
    project_check = require_permission(project_permission)

    def dependency(request: Request, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
        """See `profile_manager`."""
        raw_profile = request.path_params.get("profile_id")
        raw_org = request.path_params.get("organization_id")
        if raw_profile is not None and raw_org is not None:
            profile = db.get(GovernanceProfile, UUID(str(raw_profile)))
            if profile is not None and profile.project_id is not None and profile.organization_id == UUID(str(raw_org)):
                return project_check(_owner_request(request, profile.project_id), current_user, db)
        return org_check(request, current_user, db)

    return dependency


def require_may_write(db: Session, profile: GovernanceProfile, kind: str | None = None) -> None:
    """Refuses a write to a project's profile that its owner may not make (`profile_resolution.require_owner_may_define`).

    Raises:
        HTTPException: 409 naming what decided.
    """
    profile_resolution.require_owner_may_define(db, profile, kind)


def authority(db: Session, profile: GovernanceProfile, user: User) -> AbstractContextManager[None]:
    """The right-to-grant check for a change to a profile's required groups or reach: made whatever the organisation chose
    for a project's profile, whose author holds no organisation-wide right."""
    return managed_grants.grant_authority(db, profile.organization_id, user, always=profile.project_id is not None)


def announce(db: Session, profile: GovernanceProfile, user: User, what: str, reached: Sequence[Project] | None = None) -> None:
    """Tells the managers of the projects a project's profile reaches that it changed (nothing for an organisation
    profile). `reached` is read before a change that removes the profile."""
    profiles.notify_reached(
        db, profile=profile, reached=profiles.reached_projects(db, profile) if reached is None else reached, actor=user,
        what=what,
    )
