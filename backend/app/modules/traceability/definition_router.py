"""
Module: modules.traceability.definition_router

The API of the control over which kinds of policy projects define for themselves.

Responsibilities:
- Read the control, preview a proposed one and save it whole (organisation).
- Read one project's position under it (project, the same answer as core's definition status route), so the module's
  agent tools can read it.

Design decisions:
- Reading and previewing need either organisation atom of the module; saving also needs, for every kind that changes,
  the atom that manages that kind.
- Saving needs a signed-in person, never an access token or an MCP tool: allowing and disallowing can each lift a
  control a project is under.
- Saving reconciles required-group access in the same transaction, since the control can switch a module on.

Dependencies: `modules.traceability.definition_control`, `services.managed_grants`, `services.rbac`.
"""

from __future__ import annotations

from dataclasses import asdict
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import refuse_personal_access_token
from app.models.organization import Organization
from app.models.user import User
from app.modules.traceability import definition_control, profile_resolution
from app.modules.traceability._shared import MANAGE_ORG_GOVERNANCE, MANAGE_ORG_TRACEABILITY
from app.modules.traceability.schemas import (
    DefinitionControlIn,
    DefinitionControlOut,
    DefinitionEffectOut,
    DefinitionExemptionOut,
    DefinitionGeneralSettingOut,
    DefinitionKindSettingOut,
    DefinitionPreviewOut,
    DefinitionSwitchedOnOut,
    ProjectAccessChangeOut,
)
from app.routers.project_definitions import definitions_response
from app.schemas.project_definition import ProjectDefinitionsOut
from app.services import managed_grants, project_definitions
from app.services.lookups import project_or_404
from app.services.rbac import get_effective_permissions, require_permission, require_project_view

org_routes = APIRouter()
project_routes = APIRouter()

_manage = require_permission(MANAGE_ORG_GOVERNANCE, MANAGE_ORG_TRACEABILITY)


@project_routes.get("/definition-status", response_model=ProjectDefinitionsOut)
def get_project_definition_status(
    project_id: UUID, current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> ProjectDefinitionsOut:
    """Whether the project may define each kind of policy, and whether it shares its own with child projects."""
    return definitions_response(db, project_or_404(db, project_id), current_user)


def _org_or_404(db: Session, organization_id: UUID) -> Organization:
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    return org


def _held(db: Session, user: User, organization_id: UUID) -> set[str]:
    return get_effective_permissions(db, user.id, organization_id=organization_id)


def _control_of(payload: DefinitionControlIn) -> definition_control.Control:
    """The request body as a control.

    Raises:
        HTTPException: 422 for a kind given twice.
    """
    kinds = [entry.kind for entry in payload.settings]
    if len(kinds) != len(set(kinds)):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A kind of project policy is given twice.")
    return definition_control.Control(
        general=definition_control.KindRule(payload.general.allowed, payload.general.inherit).stored,
        rules={entry.kind: definition_control.KindRule(entry.allowed, entry.inherit).stored for entry in payload.settings},
        exemptions=tuple(
            definition_control.ExemptionSpec(
                e.project_id, e.allows, e.include_children, e.inherit, frozenset(e.kinds), e.reason,
            )
            for e in payload.exemptions
        ),
    )


def _response(db: Session, organization_id: UUID, user: User) -> DefinitionControlOut:
    """The control with every kind's setting and what the caller may change."""
    control = definition_control.read(db, organization_id)
    held = _held(db, user, organization_id)
    labels = project_definitions.labels()
    projects = profile_resolution.project_labels(db, [e.project_id for e in control.exemptions])
    order = [kind.key for kind in definition_control.CONTROLLED_KINDS]
    return DefinitionControlOut(
        general=DefinitionGeneralSettingOut(
            allowed=control.general.allowed, inherit=control.general.inherit,
            can_change=all(kind.permission in held for kind in definition_control.CONTROLLED_KINDS),
        ),
        settings=[
            DefinitionKindSettingOut(
                kind=kind.key, own=kind.key in control.rules, label=labels[kind.key], allowed=kind.key not in control.restricted,
                inherit=control.restricted.get(kind.key, False), can_change=kind.permission in held,
                inheritable=kind.key not in definition_control.NOT_INHERITABLE,
            )
            for kind in definition_control.CONTROLLED_KINDS
        ],
        exemptions=sorted(
            (
                DefinitionExemptionOut(
                    project_id=e.project_id, project_name=projects.get(e.project_id, ("", ""))[0],
                    project_code=projects.get(e.project_id, ("", ""))[1], allows=e.allows,
                    include_children=e.include_children, inherit=e.inherit,
                    kinds=sorted(e.kinds, key=order.index), reason=e.reason,
                )
                for e in control.exemptions
            ),
            key=lambda e: (e.project_name.casefold(), str(e.project_id), e.allows),
        ),
    )


@org_routes.get("/definition-control", response_model=DefinitionControlOut)
def get_definition_control(
    organization_id: UUID, current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> DefinitionControlOut:
    """Which kinds of policy projects may define for themselves, and the exempt projects."""
    _org_or_404(db, organization_id)
    return _response(db, organization_id, current_user)


@org_routes.post("/definition-control/preview", response_model=DefinitionPreviewOut)
def preview_definition_control(
    organization_id: UUID, payload: DefinitionControlIn,
    current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> DefinitionPreviewOut:
    """What saving the control would change, without saving it."""
    org = _org_or_404(db, organization_id)
    control = _control_of(payload)
    definition_control.require_authority(
        _held(db, current_user, organization_id), definition_control.read(db, organization_id), control,
    )
    found = definition_control.preview(db, org, control)
    labels = project_definitions.labels()
    return DefinitionPreviewOut(
        changes=[
            DefinitionEffectOut(
                project_id=c.project_id, project_name=c.project_name, kind=c.kind, label=labels[c.kind],
                items=list(c.items), was_from=c.was_from, now_from=c.now_from,
            )
            for c in found.changes
        ],
        switched_on=[
            DefinitionSwitchedOnOut(project_id=project_id, project_name=name, part=part)
            for project_id, name, part in found.switched_on
        ],
        access=[ProjectAccessChangeOut.model_validate(asdict(c)) for c in found.access],
    )


@org_routes.put(
    "/definition-control", response_model=DefinitionControlOut, dependencies=[Depends(refuse_personal_access_token)],
)
def set_definition_control(
    organization_id: UUID, payload: DefinitionControlIn,
    current_user: User = Depends(_manage), db: Session = Depends(get_db),
) -> DefinitionControlOut:
    """Saves the whole control. Needs a signed-in person who manages every kind the change touches."""
    _org_or_404(db, organization_id)
    control = _control_of(payload)
    definition_control.require_authority(
        _held(db, current_user, organization_id), definition_control.read(db, organization_id), control,
    )
    definition_control.replace(db, organization_id=organization_id, control=control, actor_id=current_user.id)
    managed_grants.sync_organization(db, organization_id, actor=current_user)
    db.commit()
    return _response(db, organization_id, current_user)
