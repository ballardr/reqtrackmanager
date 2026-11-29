"""
Module: modules.traceability.cross_project_router

API of the organisation's cross-project counting setting, included into the module's organisation router.

Design decisions:
- Both routes need the module and its `cross_project_traceability` part on for the organisation and the
  `manage_org_traceability` permission, with no server-administrator bypass: the setting decides what a person learns
  about projects they cannot open, which belongs to the customer's process.
- A project learns the setting that applies to it from its status responses, so there is no project route.

Dependencies: `modules.traceability.cross_project` (service), `services.rbac` (gates).
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.organization import Organization
from app.models.user import User
from app.modules.traceability import cross_project
from app.modules.traceability._shared import CROSS_PROJECT_TRACEABILITY, MANAGE_ORG_TRACEABILITY, TRACEABILITY_MODULE_KEY
from app.modules.traceability.schemas import CrossProjectSettingsIn, CrossProjectSettingsOut
from app.services.rbac import require_org_module_enabled, require_org_subcomponent_enabled, require_permission

org_routes = APIRouter()

_org_manage = require_permission(MANAGE_ORG_TRACEABILITY, server_admin_bypass=False)
_org_guards = [
    Depends(require_org_module_enabled(TRACEABILITY_MODULE_KEY)),
    Depends(require_org_subcomponent_enabled(TRACEABILITY_MODULE_KEY, CROSS_PROJECT_TRACEABILITY)),
]


def _org_or_404(db: Session, organization_id: UUID) -> Organization:
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    return org


@org_routes.get("/cross-project-settings", response_model=CrossProjectSettingsOut, dependencies=_org_guards)
def get_cross_project_settings(
    organization_id: UUID, current_user: User = Depends(_org_manage), db: Session = Depends(get_db),
) -> CrossProjectSettingsOut:
    """Whose access decides which links into parent and child projects status screens count (the viewer's when the
    organisation has made no choice)."""
    _org_or_404(db, organization_id)
    return CrossProjectSettingsOut(counting=cross_project.counting_mode(db, organization_id))


@org_routes.put("/cross-project-settings", response_model=CrossProjectSettingsOut, dependencies=_org_guards)
def set_cross_project_settings(
    organization_id: UUID, payload: CrossProjectSettingsIn, current_user: User = Depends(_org_manage),
    db: Session = Depends(get_db),
) -> CrossProjectSettingsOut:
    """Sets whose access decides which links status screens count. Baseline and approval checks are not affected."""
    cross_project.set_counting_mode(
        db, organization=_org_or_404(db, organization_id), counting=payload.counting, actor_id=current_user.id,
    )
    db.commit()
    return CrossProjectSettingsOut(counting=cross_project.counting_mode(db, organization_id))
