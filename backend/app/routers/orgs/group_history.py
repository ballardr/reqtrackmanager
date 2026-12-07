"""
Module: routers.orgs.group_history

API of a group's change history (`services.group_history`): the history of one organisation group, and the history of
every group of the organisation (organisation groups and project groups, including deleted ones), each as a filtered
page and a CSV export.

Design decisions:
- One group's history is read by an organisation administrator and by a manager of that group; the organisation-wide
  history by organisation administrators only. Server administration gives no access inside an organisation.
- The history is read-only: nothing writes to the trail except the export's own event.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.enums import OrgRole
from app.models.user import User
from app.schemas.group_history import GroupHistoryPageOut
from app.schemas.principal import PrincipalOut
from app.services import group_history, group_managers
from app.services.downloads import file_response
from app.services.rbac import require_org_role

router = APIRouter(tags=["orgs-group-history"])

_SINCE = Query(None, description="Only changes at or after this UTC instant.")
_UNTIL = Query(None, description="Only changes at or before this UTC instant.")
_CATEGORY = Query([], description="Only these kinds of change: `membership`, `managers`, `roles` or `settings`.")
_PERSON = Query([], description="Only changes made by, or naming, these people (user ids).")
_ORDER = Query("desc", description="`desc` (the default, newest first) or `asc`.")


def _filter_keys(since: datetime | None, until: datetime | None, category: list[str], person: list[UUID]) -> list[str]:
    """The names of the filters in use, for the export event."""
    return [
        name for name, given in (
            ("since", since), ("until", until), ("category", category or None), ("person", person or None),
        ) if given
    ]


@router.get("/{organization_id}/groups/{group_id}/history", response_model=GroupHistoryPageOut)
def get_org_group_history(
    organization_id: UUID,
    group_id: UUID,
    since: datetime | None = _SINCE,
    until: datetime | None = _UNTIL,
    category: list[str] = _CATEGORY,
    person: list[UUID] = _PERSON,
    order: Literal["asc", "desc"] = _ORDER,
    limit: int = Query(30, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR, OrgRole.MEMBER)),
    db: Session = Depends(get_db),
) -> GroupHistoryPageOut:
    """The recorded changes to one organisation group, filtered and paged.

    Raises:
        HTTPException: 404 the group is not in this organisation; 403 the caller neither administers nor manages the
            group; 422 an unknown kind.
    """
    managed = group_managers.load_org_group(db, organization_id, group_id)
    group_managers.require_member_rights(db, current_user, managed)
    flt = group_history.build_filter(since=since, until=until, categories=category, people=person)
    entries, total = group_history.page(
        db, group_history.HistoryScope(organization_id, "org_group", group_id), flt, limit=limit, offset=offset,
        descending=order == "desc",
    )
    return GroupHistoryPageOut(entries=entries, total=total)


@router.get("/{organization_id}/groups/{group_id}/history/export", responses={200: {"content": {"text/csv": {}}}})
def export_org_group_history(
    organization_id: UUID,
    group_id: UUID,
    since: datetime | None = _SINCE,
    until: datetime | None = _UNTIL,
    category: list[str] = _CATEGORY,
    person: list[UUID] = _PERSON,
    order: Literal["asc", "desc"] = _ORDER,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR, OrgRole.MEMBER)),
    db: Session = Depends(get_db),
) -> Response:
    """One organisation group's filtered history as CSV, under the same rights as reading it. One audit event records
    the export with counts and filter names.

    Raises:
        HTTPException: as `get_org_group_history`; 413 more entries than one file holds.
    """
    managed = group_managers.load_org_group(db, organization_id, group_id)
    group_managers.require_member_rights(db, current_user, managed)
    flt = group_history.build_filter(since=since, until=until, categories=category, people=person)
    content = group_history.export_csv(
        db, current_user, group_history.HistoryScope(organization_id, "org_group", group_id), flt,
        filter_keys=_filter_keys(since, until, category, person), descending=order == "desc",
    )
    return file_response(content, "group-history", "csv")


@router.get("/{organization_id}/group-history", response_model=GroupHistoryPageOut)
def get_org_group_history_all(
    organization_id: UUID,
    since: datetime | None = _SINCE,
    until: datetime | None = _UNTIL,
    category: list[str] = _CATEGORY,
    person: list[UUID] = _PERSON,
    order: Literal["asc", "desc"] = _ORDER,
    limit: int = Query(30, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
) -> GroupHistoryPageOut:
    """The recorded changes to every group of the organisation, organisation groups and project groups, including
    groups that no longer exist.

    Raises:
        HTTPException: 422 an unknown kind.
    """
    flt = group_history.build_filter(since=since, until=until, categories=category, people=person)
    entries, total = group_history.page(
        db, group_history.HistoryScope(organization_id), flt, limit=limit, offset=offset, descending=order == "desc",
    )
    return GroupHistoryPageOut(entries=entries, total=total)


@router.get("/{organization_id}/group-history/export", responses={200: {"content": {"text/csv": {}}}})
def export_org_group_history_all(
    organization_id: UUID,
    since: datetime | None = _SINCE,
    until: datetime | None = _UNTIL,
    category: list[str] = _CATEGORY,
    person: list[UUID] = _PERSON,
    order: Literal["asc", "desc"] = _ORDER,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)),
    db: Session = Depends(get_db),
) -> Response:
    """The organisation-wide group history as CSV. One audit event records the export with counts and filter names.

    Raises:
        HTTPException: 413 more entries than one file holds; 422 an unknown kind.
    """
    flt = group_history.build_filter(since=since, until=until, categories=category, people=person)
    content = group_history.export_csv(
        db, current_user, group_history.HistoryScope(organization_id), flt,
        filter_keys=_filter_keys(since, until, category, person), descending=order == "desc",
    )
    return file_response(content, "group-history", "csv")


@router.get("/{organization_id}/group-history/people", response_model=list[PrincipalOut])
def get_group_history_people(
    organization_id: UUID,
    person: list[UUID] = _PERSON,
    current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR, OrgRole.MEMBER)),
    db: Session = Depends(get_db),
) -> list[PrincipalOut]:
    """The people of a history filter, named for display, so a filter restored from a link shows names. Only people of
    this organisation are named."""
    return group_history.named_people(db, organization_id, person)
