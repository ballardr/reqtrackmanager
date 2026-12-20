"""
Module: routers.project_configuration

`GET /api/v1/projects/{project_id}/configuration`: how a project is configured, as one read with selectable sections, and
`GET /api/v1/projects/{project_id}/configuration-locks`: the settings a governance profile locks in the project.

Responsibilities:
- Resolve the `sections` option (a comma-separated list of section addresses; omitted means every readable section) and
  answer with the values, the sections withheld from the caller and the list of every section of the project.
- Apply the project gate once (organisation active, two-factor, token scope, a project role or the right to manage settings);
  each section then applies the permission of the existing read it repeats (`services.project_configuration`).

Design decisions:
- One route with sections, not a route per setting: a client names what it needs and a module adds sections without a core edit.
- Read only; changing settings stays with the screens and their routes.
- The locks read names a profile and the value it requires, never another record, so any member of the project may read it:
  a screen needs it to explain why a field is unavailable.

Dependencies: `services.project_configuration`.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.schemas.configuration_lock import LockedSettingOut
from app.services import configuration_enforcement, project_configuration
from app.services.lookups import project_or_404
from app.services.rbac import require_project_view_or_manage

router = APIRouter(prefix="/api/v1/projects/{project_id}", tags=["project-configuration"])


@router.get("/configuration")
def get_project_configuration(
    project_id: UUID,
    sections: str | None = Query(
        None,
        max_length=2000,
        description="Comma-separated section addresses to read (core sections such as `stages`, module sections such as "
        "`decisions.decision_types`); omit to read every section the caller may read.",
    ),
    current_user: User = Depends(require_project_view_or_manage),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Reads how the project is configured: the effective values of each requested section.

    A requested section the caller may not read is listed in `withheld` with the reason, so a missing value is never silent.
    `available` lists every section of the project with its name, description and whether the caller may read it.

    Raises:
        HTTPException: 404 for an unknown project; 422 for a section address the project does not have.
    """
    project = project_or_404(db, project_id)
    requested = None if sections is None else [s.strip() for s in sections.split(",") if s.strip()]
    try:
        return project_configuration.build_configuration(db, current_user, project, requested)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


@router.get("/configuration-locks", response_model=list[LockedSettingOut])
def get_project_configuration_locks(
    project_id: UUID, current_user: User = Depends(require_project_view_or_manage), db: Session = Depends(get_db),
) -> list[LockedSettingOut]:
    """The settings a governance profile locks in the project, with the profiles that lock each and the value required.

    Raises:
        HTTPException: 404 for an unknown project.
    """
    project_or_404(db, project_id)
    return [
        LockedSettingOut(key=lock.key, name=lock.name, sources=list(lock.sources), required=lock.required, value=lock.value)
        for lock in sorted(configuration_enforcement.locked_settings(db, project_id).values(), key=lambda lock: lock.name.casefold())
    ]
