"""
Module: routers.orgs.audit_log

API of the organisation audit log (`services.org_audit_log`): a filtered page, the filter choices, the names of the
people and groups of a filter, and the CSV export.

Design decisions:
- Every route needs `view_org_audit_log`, which organisation administrators hold and a custom role can give to a user or
  an organisation group, with no server-administrator bypass: server administration gives no access to data within an
  organisation.
- The log is read-only here; nothing writes to the trail except the export's own event.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.organization import Organization
from app.models.user import User
from app.schemas.audit import OrgAuditEntryOut, OrgAuditFacetsOut
from app.schemas.principal import PrincipalOut
from app.services import heavy_work, org_audit_log
from app.services.downloads import file_response, filename_safe
from app.services.rbac import VIEW_ORG_AUDIT_LOG, require_permission

router = APIRouter(tags=["orgs-audit-log"])

_view = require_permission(VIEW_ORG_AUDIT_LOG)

_SORT = Query("time", description="The column that orders the log.")
_ORDER = Query("desc", description="`desc` (the default, newest first by time) or `asc`.")
_ENTITY_TYPE = Query([], description="Only events about these record types.")
_ACTION = Query([], description="Only these actions.")
_ACTOR = Query([], description="Only events by these people or groups, each `user:<id>` or `org_group:<id>`.")


def _org_or_404(db: Session, organization_id: UUID) -> Organization:
    organization = db.get(Organization, organization_id)
    if organization is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    return organization


@router.get("/{organization_id}/audit-log", response_model=list[OrgAuditEntryOut])
def get_org_audit_log(
    organization_id: UUID,
    response: Response,
    since: datetime | None = None,
    until: datetime | None = None,
    entity_type: list[str] = _ENTITY_TYPE,
    action: list[str] = _ACTION,
    actor: list[str] = _ACTOR,
    sort: org_audit_log.SortKey = _SORT,
    order: Literal["asc", "desc"] = _ORDER,
    limit: int = Query(30, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(_view),
    db: Session = Depends(get_db),
) -> list[OrgAuditEntryOut]:
    """The organisation's configuration and control events, filtered and paged; the match count is in `X-Total-Count`.
    Project record activity is not part of it.

    Raises:
        HTTPException: 404 the organisation; 422 a malformed person or a group of another organisation.
    """
    organization = _org_or_404(db, organization_id)
    flt = org_audit_log.build_filter(
        db, organization, since=since, until=until, entity_types=entity_type, actions=action, actors=actor,
    )
    entries, total = org_audit_log.page(
        db, organization, flt, limit=limit, offset=offset, sort=sort, descending=order == "desc",
    )
    response.headers["X-Total-Count"] = str(total)
    return entries


@router.get("/{organization_id}/audit-log/facets", response_model=OrgAuditFacetsOut)
def get_org_audit_log_facets(
    organization_id: UUID, current_user: User = Depends(_view), db: Session = Depends(get_db),
) -> OrgAuditFacetsOut:
    """The record types and actions the log holds and how many events it has."""
    types, actions, total = org_audit_log.facets(db, _org_or_404(db, organization_id))
    return OrgAuditFacetsOut(entity_types=types, actions=actions, total=total)


@router.get("/{organization_id}/audit-log/actors", response_model=list[PrincipalOut])
def get_org_audit_log_actors(
    organization_id: UUID, actor: list[str] = _ACTOR, current_user: User = Depends(_view), db: Session = Depends(get_db),
) -> list[PrincipalOut]:
    """The people and groups of a filter, named for display."""
    return org_audit_log.named_actors(db, _org_or_404(db, organization_id), actor)


@router.get("/{organization_id}/audit-log/export", responses={200: {"content": {"text/csv": {}}}})
def export_org_audit_log(
    organization_id: UUID,
    since: datetime | None = None,
    until: datetime | None = None,
    entity_type: list[str] = _ENTITY_TYPE,
    action: list[str] = _ACTION,
    actor: list[str] = _ACTOR,
    sort: org_audit_log.SortKey = _SORT,
    order: Literal["asc", "desc"] = _ORDER,
    current_user: User = Depends(_view),
    db: Session = Depends(get_db),
) -> Response:
    """The filtered log as CSV, in the order asked for. The Person column follows the personal-data export rule. One audit event
    records the export with counts and filter names.

    Raises:
        HTTPException: 404 the organisation; 413 more events than one file holds; 422 a bad filter.
    """
    organization = _org_or_404(db, organization_id)
    flt = org_audit_log.build_filter(
        db, organization, since=since, until=until, entity_types=entity_type, actions=action, actors=actor,
    )
    heavy_work.begin(organization_id, "export")
    filter_keys = [
        name for name, given in (
            ("since", since), ("until", until), ("entity_type", entity_type or None), ("action", action or None),
            ("actor", actor or None),
        ) if given
    ]
    content = org_audit_log.export_csv(
        db, current_user, organization, flt, filter_keys=filter_keys, sort=sort, descending=order == "desc",
    )
    stem = f"{filename_safe(organization.name, fallback='organisation')}-audit-log"
    return file_response(content, stem, "csv")
