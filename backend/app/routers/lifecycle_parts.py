"""
Module: routers.lifecycle_parts

`GET /projects/{project_id}/artefacts/{type}/{id}/lifecycle-parts?action=approve|withdraw`: the preview a screen shows
before approving or withdrawing a record that moves with parts (`services.lifecycle_parts`), so it asks once. A type with
no parts answers an empty list.

Authorisation: the caller must be able to open the record from the project (a record they cannot open is a 404). The
preview only reads; each part's `blocked` text is the refusal of its own entry guard, and the moves themselves are made
by the record's own status and withdraw routes under the caller's rights.
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.schemas.lifecycle_parts import LifecyclePartOut, LifecyclePartsOut
from app.services import lifecycle_parts as svc
from app.services.lifecycles import validated_type
from app.services.link_graph import ArtefactResolver
from app.services.lookups import project_or_404
from app.services.rbac import require_project_view
from app.services.tags import require_visible_record

router = APIRouter(prefix="/api/v1/projects/{project_id}", tags=["lifecycle-parts"])


@router.get("/artefacts/{artefact_type}/{record_id}/lifecycle-parts", response_model=LifecyclePartsOut)
def get_lifecycle_parts(
    project_id: UUID, artefact_type: str, record_id: UUID, action: Literal["approve", "withdraw"],
    current_user: User = Depends(require_project_view), db: Session = Depends(get_db),
) -> LifecyclePartsOut:
    """The parts approving or withdrawing the record would move, each with the state it moves to, the other live records
    that use it and whether the caller may move it."""
    project = project_or_404(db, project_id)
    validated_type(artefact_type)
    require_visible_record(ArtefactResolver(db, project, current_user.id), project, artefact_type, record_id)
    rows = []
    for row in svc.plan(db, current_user, project, artefact_type, record_id, action):
        labels = validated_type(row.part.artefact_type)[1].labels
        rows.append(LifecyclePartOut(
            artefact_type=row.part.artefact_type, id=row.part.record_id, code=row.part.code, title=row.part.title,
            state=row.part.state, state_label=labels.get(row.part.state, row.part.state),
            target=row.target, target_label=None if row.target is None else labels.get(row.target, row.target),
            used_by=list(row.part.used_by), blocked=row.blocked, offered=row.offered,
        ))
    return LifecyclePartsOut(action=action, parts=rows)
