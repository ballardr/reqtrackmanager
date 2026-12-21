"""
Module: modules.context_strategy.type_routes

The endpoints of the Strategy type list, on both routers, through the shared registrars in
`services.vocabulary_endpoints`: `/strategy-types` on the organisation's router (the organisation's list) and on the
project's (its effective list, its own additions and overrides, hiding an organisation type and restoring it).

RBAC: reading is open to every organisation member and every project member (a picker needs it), behind the module's
gates. Changing the organisation's list needs an organisation administrator, because a type name scopes approval rights
and Traceability rules. Changing a project's list needs project settings authority, as for tags and components.

Dependencies: `strategy_types`, core `services.vocabulary_endpoints`, `rbac`.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, status
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User
from app.modules.context_strategy.schemas import (
    StrategyTypeEffectiveOut,
    StrategyTypeOrgCreate,
    StrategyTypeOrgOut,
    StrategyTypeOrgUpdate,
    StrategyTypeProjectCreate,
    StrategyTypeProjectOut,
    StrategyTypeProjectOverride,
)
from app.modules.context_strategy.strategy_types import ORG_ENTITY_TYPE, PROJECT_ENTITY_TYPE, STRATEGY_TYPES
from app.services.rbac import (
    can_manage_project_settings,
    is_org_admin,
    require_org_subcomponent_enabled,
    require_project_subcomponent_enabled,
)
from app.services.vocabulary_endpoints import VocabularySchemas, register_org_vocabulary, register_project_vocabulary

PATH = "/strategy-types"
_SCHEMAS = VocabularySchemas(
    org_create=StrategyTypeOrgCreate, org_update=StrategyTypeOrgUpdate, org_out=StrategyTypeOrgOut,
    effective_out=StrategyTypeEffectiveOut, project_create=StrategyTypeProjectCreate,
    project_override=StrategyTypeProjectOverride, project_out=StrategyTypeProjectOut,
)


def _require_org_admin(db: Session, current_user: User, organization_id: uuid.UUID) -> None:
    """Gate for changing the organisation's Strategy types.

    Raises:
        HTTPException: 403 unless the caller is an organisation administrator.
    """
    if not is_org_admin(db, current_user.id, organization_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an organisation administrator may change the Strategy types.")


def _require_project_settings(db: Session, current_user: User, project: Project) -> None:
    """Gate for changing a project's Strategy types.

    Raises:
        HTTPException: 403 unless the caller has project settings authority.
    """
    if not can_manage_project_settings(db, current_user, project):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient project permissions.")


def add_organization_type_routes(router: APIRouter) -> None:
    """Adds the organisation's list of Strategy types."""
    register_org_vocabulary(
        router, path=PATH, vocabulary=STRATEGY_TYPES, entity_type=ORG_ENTITY_TYPE,
        view_dependency=require_org_subcomponent_enabled("context_strategy", "strategy"),
        require_admin=_require_org_admin, schemas=_SCHEMAS,
    )


def add_project_type_routes(router: APIRouter) -> None:
    """Adds a project's view of the list of Strategy types."""
    register_project_vocabulary(
        router, path=PATH, vocabulary=STRATEGY_TYPES, entity_type=PROJECT_ENTITY_TYPE,
        view_dependency=require_project_subcomponent_enabled("context_strategy", "strategy"),
        require_manage=_require_project_settings, schemas=_SCHEMAS,
    )
