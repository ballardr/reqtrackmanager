"""
Module: modules.workflow_capture.type_routes

The endpoints of the workflow type list, on both routers, through the shared registrars in
`services.vocabulary_endpoints`: `/workflow-types` on the organisation's router (the organisation's list) and on the
project's (its effective list, its own additions and overrides, hiding an organisation type and restoring it).

RBAC: reading is open to every organisation member and every project member (a picker needs it), behind the module's
gates. Changing the organisation's list needs an organisation administrator, because a type name scopes approval rights
and Traceability rules. Changing a project's list needs project settings authority, as for tags and components.

Dependencies: `workflow_types`, core `services.vocabulary_endpoints`, `rbac`.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, status
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.workflow_capture.constants import WORKFLOW_CAPTURE_MODULE_KEY, WORKFLOW_SUBCOMPONENT_KEY
from app.modules.workflow_capture.schemas import (
    WorkflowTypeEffectiveOut,
    WorkflowTypeOrgCreate,
    WorkflowTypeOrgOut,
    WorkflowTypeOrgUpdate,
    WorkflowTypeProjectCreate,
    WorkflowTypeProjectOut,
    WorkflowTypeProjectOverride,
)
from app.modules.workflow_capture.workflow_types import ORG_ENTITY_TYPE, PROJECT_ENTITY_TYPE, WORKFLOW_TYPES
from app.services.rbac import (
    can_manage_project_settings,
    is_org_admin,
    require_org_module_enabled,
    require_project_subcomponent_enabled,
)
from app.services.vocabulary_endpoints import VocabularySchemas, register_org_vocabulary, register_project_vocabulary

PATH = "/workflow-types"
_SCHEMAS = VocabularySchemas(
    org_create=WorkflowTypeOrgCreate, org_update=WorkflowTypeOrgUpdate, org_out=WorkflowTypeOrgOut,
    effective_out=WorkflowTypeEffectiveOut, project_create=WorkflowTypeProjectCreate,
    project_override=WorkflowTypeProjectOverride, project_out=WorkflowTypeProjectOut,
)


def _require_org_admin(db: Session, current_user: User, organization_id: uuid.UUID) -> None:
    """Gate for changing the organisation's workflow types.

    Raises:
        HTTPException: 403 unless the caller is an organisation administrator.
    """
    if not is_org_admin(db, current_user.id, organization_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an organisation administrator may change the workflow types.")


def _require_project_settings(db: Session, current_user: User, project: Project) -> None:
    """Gate for changing a project's workflow types.

    Raises:
        HTTPException: 403 unless the caller has project settings authority.
    """
    if not can_manage_project_settings(db, current_user, project):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient project permissions.")


def add_organization_type_routes(router: APIRouter) -> None:
    """Adds the organisation's list of workflow types."""
    register_org_vocabulary(
        router, path=PATH, vocabulary=WORKFLOW_TYPES, entity_type=ORG_ENTITY_TYPE,
        view_dependency=require_org_module_enabled(WORKFLOW_CAPTURE_MODULE_KEY), require_admin=_require_org_admin,
        schemas=_SCHEMAS,
    )


def add_project_type_routes(router: APIRouter) -> None:
    """Adds a project's view of the list of workflow types."""
    register_project_vocabulary(
        router, path=PATH, vocabulary=WORKFLOW_TYPES, entity_type=PROJECT_ENTITY_TYPE,
        view_dependency=require_project_subcomponent_enabled(WORKFLOW_CAPTURE_MODULE_KEY, WORKFLOW_SUBCOMPONENT_KEY),
        require_manage=_require_project_settings, schemas=_SCHEMAS,
    )
