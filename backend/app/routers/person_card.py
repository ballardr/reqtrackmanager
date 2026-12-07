"""
Module: routers.person_card

The person hover card's lookup: one person's name, handle, email address and (in a project) effective roles, limited to
what the caller may see. The rules live in `services.person_card`.

Access: an organisation member for the organisation route; a viewer of the project for the project route. A person who is
not a member of the organisation answers 404, never confirming that the account exists elsewhere.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.enums import OrgRole
from app.models.user import User
from app.schemas.person_card import PersonCardOut
from app.services import person_card
from app.services.lookups import project_or_404
from app.services.rbac import require_org_role, require_project_view_or_manage

org_router = APIRouter(prefix="/api/v1/orgs/{organization_id}/people", tags=["person-card"])
project_router = APIRouter(prefix="/api/v1/projects/{project_id}/people", tags=["person-card"])

_ANY_ORG_ROLE = (OrgRole.ORG_ADMIN, OrgRole.PROJECT_CREATOR, OrgRole.MEMBER)
_NOT_FOUND = "Person not found."


@org_router.get("/{user_id}/card", response_model=PersonCardOut)
def get_org_person_card(
    organization_id: UUID, user_id: UUID, current_user: User = Depends(require_org_role(*_ANY_ORG_ROLE)),
    db: Session = Depends(get_db),
) -> PersonCardOut:
    """The card of an organisation member, without project roles.

    Raises:
        HTTPException: 404 when the person is not a member of the organisation.
    """
    card = person_card.build(db, organization_id, user_id, viewer=current_user)
    if card is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_FOUND)
    return card


@project_router.get("/{user_id}/card", response_model=PersonCardOut)
def get_project_person_card(
    project_id: UUID, user_id: UUID, current_user: User = Depends(require_project_view_or_manage),
    db: Session = Depends(get_db),
) -> PersonCardOut:
    """The card of a member of the project's organisation, with their effective project roles when the project's
    setting lets the caller read members' roles (`roles` is `null` otherwise).

    Raises:
        HTTPException: 404 when the person is not a member of the project's organisation.
    """
    project = project_or_404(db, project_id)
    card = person_card.build(db, project.organization_id, user_id, viewer=current_user, project=project)
    if card is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_FOUND)
    return card
