"""
Module: routers.record_rights

What the caller may do to one record, for its page to offer only that:
- `GET /projects/{project_id}/artefacts/{type}/{id}/rights`: a record read in a project, its own or one of the
  organisation's.
- `GET /orgs/{organization_id}/artefacts/{type}/{id}/rights`: a record the organisation owns, read from the organisation's
  own page, where there is no project to read the rights from.

Design decisions:
- The answer informs the screen and authorises nothing: each action is checked again when it is made.
- A record the caller cannot open is a 404, as is a type that states no rights.

Dependencies: `services.record_rights`, `services.link_authoring` (the record the page opens).
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.enums import OrgRole
from app.models.user import User
from app.modules.registry import get_organization_artefact_summary
from app.schemas.record_rights import RecordRightsOut
from app.services.link_authoring import require_page_artefact
from app.services.link_graph import ArtefactResolver
from app.services.lookups import project_or_404
from app.services.rbac import require_org_role, require_project_view
from app.services.record_rights import organization_rights_of, rights_of

router = APIRouter(prefix="/api/v1/projects/{project_id}/artefacts", tags=["record-rights"])
org_router = APIRouter(prefix="/api/v1/orgs/{organization_id}/artefacts", tags=["record-rights"])

_ANY_ORG_MEMBER = require_org_role(OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR, OrgRole.MEMBER)


def _out(rights: list[str] | None) -> RecordRightsOut:
    """The response for the rights held.

    Raises:
        HTTPException: 404 for a type that does not state its rights.
    """
    if rights is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This record type does not state its rights.")
    return RecordRightsOut(rights=rights)


@router.get("/{artefact_type}/{artefact_id}/rights", response_model=RecordRightsOut)
def get_record_rights(
    project_id: UUID, artefact_type: str, artefact_id: UUID, current_user: User = Depends(require_project_view),
    db: Session = Depends(get_db),
) -> RecordRightsOut:
    """What the caller may do to the record, so that a screen offers only that. Each action is checked again when it is made.

    Raises:
        HTTPException: 404 the record is not one the caller can open, or its type does not state its rights.
    """
    project = project_or_404(db, project_id)
    require_page_artefact(db, ArtefactResolver(db, project, current_user.id), project, artefact_type, artefact_id)
    return _out(rights_of(db, current_user, project, artefact_type, artefact_id))


@org_router.get("/{artefact_type}/{artefact_id}/rights", response_model=RecordRightsOut)
def get_organization_record_rights(
    organization_id: UUID, artefact_type: str, artefact_id: UUID, current_user: User = Depends(_ANY_ORG_MEMBER),
    db: Session = Depends(get_db),
) -> RecordRightsOut:
    """What the caller may do to a record the organisation owns, so that a screen offers only that.

    Raises:
        HTTPException: 403 the caller is not a member of the organisation; 404 the organisation does not own the record, or
            its type states no rights on an organisation's record.
    """
    if get_organization_artefact_summary(db, organization_id, artefact_type, artefact_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Record not found.")
    return _out(organization_rights_of(db, current_user, organization_id, artefact_type, artefact_id))
