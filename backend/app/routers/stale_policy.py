"""
Module: routers.stale_policy

The stale record policy and the "Still needed" confirmation:
- `GET/POST/DELETE .../stale-policy`: the thresholds of an organisation and of a project (rows by record type, or `*` for every
  type) with the thresholds in force for each type and the source of each.
- `POST .../artefacts/{type}/{id}/still-needed`: a person says the record is still wanted, which resets its stale clock.
Project routes sit under `/projects/{project_id}`, organisation routes under `/orgs/{organization_id}`.

Authorisation: reading follows project view or organisation membership; changing a tier needs project settings authority or an
organisation administrator, like the other lifecycle settings; confirming needs the right to open the record and be one of its
owners, its creator or a manager of its type (`services.record_staleness`).
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.enums import OrgRole
from app.models.project import Project
from app.models.stale_policy import ALL_TYPES
from app.models.user import User
from app.modules.registry import ALL_TYPES_LABEL, get_lifecycles, get_not_abandonable_types, working_states
from app.routers.withdrawal import _org_record, _project_record
from app.schemas.stale_policy import (
    StaleEffectiveOut,
    StalePolicyOut,
    StaleReasonOut,
    StaleRowIn,
    StaleRowOut,
    StaleTypeOut,
)
from app.services import record_staleness, stale_policy
from app.services.lookups import project_or_404
from app.services.rbac import can_manage_project_settings, is_org_admin, require_org_role, require_project_view

router = APIRouter(prefix="/api/v1/projects/{project_id}", tags=["stale-policy"])
org_router = APIRouter(prefix="/api/v1/orgs/{organization_id}", tags=["stale-policy"])

_ANY_ORG_MEMBER = require_org_role(OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR, OrgRole.MEMBER)


def _require_org_admin(db: Session, user: User, organization_id: UUID) -> None:
    """Raises 403 unless `user` is an administrator of the organisation."""
    if not is_org_admin(db, user.id, organization_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an organisation administrator may change this.")


def _require_project_settings(db: Session, user: User, project: Project) -> None:
    """Raises 403 unless `user` has project settings authority."""
    if not can_manage_project_settings(db, user, project):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient project permissions.")


def _policy_out(db: Session, organization_id: UUID, project_id: UUID | None) -> StalePolicyOut:
    """The tier's rows and the thresholds in force for every type with a working state."""
    rows = [
        StaleRowOut(
            artefact_type=row.artefact_type, remind_after_days=row.remind_after_days, abandon_after_days=row.abandon_after_days,
            post_comment=row.post_comment, abandon_reason_id=row.abandon_reason_id,
        )
        for row in stale_policy.list_rows(db, organization_id, project_id)
    ]
    sources = stale_policy.sources_for(db, organization_id, project_id)
    effective: list[StaleEffectiveOut] = []
    working = [
        (artefact_type, definition.label)
        for artefact_type, (_module_key, definition) in sorted(get_lifecycles().items(), key=lambda item: item[1][1].label.casefold())
        if working_states(definition) and definition.access is not None
    ]
    for artefact_type, label in [(ALL_TYPES, ALL_TYPES_LABEL), *working]:
        thresholds = stale_policy.resolve_thresholds(sources, artefact_type)
        effective.append(StaleEffectiveOut(
            artefact_type=artefact_type, label=label, remind_after_days=thresholds.remind_after_days,
            abandon_after_days=None if artefact_type in get_not_abandonable_types() else thresholds.abandon_after_days,
            post_comment=thresholds.post_comment, remind_source=thresholds.remind_source,
            abandon_source=thresholds.abandon_source, profile_names=list(thresholds.profile_names),
            specific=any(artefact_type in rules for _, rules in sources),
        ))
    return StalePolicyOut(
        rows=rows, effective=effective,
        types=[StaleTypeOut(artefact_type=t, label=label, can_abandon=can) for t, label, can in stale_policy.stale_types()],
        reasons=[StaleReasonOut(id=r.id, name=r.name) for r in stale_policy.offered_reasons(db, organization_id)],
    )


@org_router.get("/stale-policy", response_model=StalePolicyOut)
def get_org_policy(
    organization_id: UUID, current_user: User = Depends(_ANY_ORG_MEMBER), db: Session = Depends(get_db),
) -> StalePolicyOut:
    """The organisation's stale thresholds and what is in force for its own records."""
    return _policy_out(db, organization_id, None)


@org_router.post("/stale-policy", response_model=StalePolicyOut)
def set_org_row(
    organization_id: UUID, body: StaleRowIn, current_user: User = Depends(_ANY_ORG_MEMBER), db: Session = Depends(get_db),
) -> StalePolicyOut:
    """Sets the organisation's thresholds for one record type (or `*`)."""
    _require_org_admin(db, current_user, organization_id)
    stale_policy.set_row(
        db, organization_id=organization_id, project_id=None, artefact_type=body.artefact_type,
        remind_after_days=body.remind_after_days, abandon_after_days=body.abandon_after_days, post_comment=body.post_comment,
        abandon_reason_id=body.abandon_reason_id, actor_id=current_user.id,
    )
    db.commit()
    return _policy_out(db, organization_id, None)


@org_router.delete("/stale-policy/{artefact_type}", response_model=StalePolicyOut)
def delete_org_row(
    organization_id: UUID, artefact_type: str, current_user: User = Depends(_ANY_ORG_MEMBER), db: Session = Depends(get_db),
) -> StalePolicyOut:
    """Removes the organisation's thresholds for one record type (or `*`)."""
    _require_org_admin(db, current_user, organization_id)
    stale_policy.delete_row(
        db, organization_id=organization_id, project_id=None, artefact_type=artefact_type, actor_id=current_user.id,
    )
    db.commit()
    return _policy_out(db, organization_id, None)


@router.get("/stale-policy", response_model=StalePolicyOut)
def get_project_policy(
    project_id: UUID, current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> StalePolicyOut:
    """The project's own stale thresholds and what is in force for its records, from every source."""
    project = project_or_404(db, project_id)
    return _policy_out(db, project.organization_id, project.id)


@router.post("/stale-policy", response_model=StalePolicyOut)
def set_project_row(
    project_id: UUID, body: StaleRowIn, current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> StalePolicyOut:
    """Sets the project's thresholds for one record type (or `*`)."""
    project = project_or_404(db, project_id)
    _require_project_settings(db, current_user, project)
    stale_policy.set_row(
        db, organization_id=project.organization_id, project_id=project.id, artefact_type=body.artefact_type,
        remind_after_days=body.remind_after_days, abandon_after_days=body.abandon_after_days, post_comment=body.post_comment,
        abandon_reason_id=body.abandon_reason_id, actor_id=current_user.id,
    )
    db.commit()
    return _policy_out(db, project.organization_id, project.id)


@router.delete("/stale-policy/{artefact_type}", response_model=StalePolicyOut)
def delete_project_row(
    project_id: UUID, artefact_type: str, current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> StalePolicyOut:
    """Removes the project's thresholds for one record type (or `*`)."""
    project = project_or_404(db, project_id)
    _require_project_settings(db, current_user, project)
    stale_policy.delete_row(
        db, organization_id=project.organization_id, project_id=project.id, artefact_type=artefact_type,
        actor_id=current_user.id,
    )
    db.commit()
    return _policy_out(db, project.organization_id, project.id)


@router.post("/artefacts/{artefact_type}/{record_id}/still-needed", status_code=status.HTTP_204_NO_CONTENT)
def confirm_project_record(
    project_id: UUID, artefact_type: str, record_id: UUID, current_user: User = Depends(require_project_view),
    db: Session = Depends(get_db),
) -> Response:
    """Says a record of the project is still needed, which resets its stale clock."""
    _project_record(db, project_id, current_user, artefact_type, record_id)
    record_staleness.confirm_still_needed(db, current_user, artefact_type, record_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@org_router.post("/artefacts/{artefact_type}/{record_id}/still-needed", status_code=status.HTTP_204_NO_CONTENT)
def confirm_org_record(
    organization_id: UUID, artefact_type: str, record_id: UUID, current_user: User = Depends(_ANY_ORG_MEMBER),
    db: Session = Depends(get_db),
) -> Response:
    """Says a record the organisation owns is still needed."""
    _org_record(db, organization_id, artefact_type, record_id)
    record_staleness.confirm_still_needed(db, current_user, artefact_type, record_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

