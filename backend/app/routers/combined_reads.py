"""
Module: routers.combined_reads

The combined reads a page makes when it opens: the application shell, on its own or for a project, and a record's detail
page. Each returns the answers of existing GET routes (`services.combined_reads`), and each of those routes still applies
its own access checks.

External dependencies: `services.combined_reads`, `modules.registry` (the reads modules add).
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models.organization import UserOrgRole
from app.models.user import User
from app.modules.registry import get_record_page_reads, get_shell_reads
from app.modules.seams import PageRead
from app.schemas.combined_reads import CombinedReadOut
from app.services import combined_reads
from app.services.lookups import project_or_404
from app.services.rbac import require_project_view_or_manage

router = APIRouter(tags=["combined-reads"])

ArtefactType = Annotated[str, Path(pattern=r"^[a-z][a-z0-9_]*$", max_length=64)]


def _own_organization_ids(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[UUID]:
    """The organisations the caller belongs to, the first `MAX_SHELL_ORGANIZATIONS` of them."""
    return list(db.scalars(
        select(UserOrgRole.organization_id).where(UserOrgRole.user_id == user.id)
        .distinct().order_by(UserOrgRole.organization_id).limit(combined_reads.MAX_SHELL_ORGANIZATIONS)
    ))


@router.get("/api/v1/me/page-shell", response_model=CombinedReadOut)
async def read_page_shell(
    request: Request, organization_ids: list[UUID] = Depends(_own_organization_ids), db: Session = Depends(get_db),
) -> Response:
    """What the application shell needs whichever page is open. A part the caller may not read is left out."""
    reads: list[tuple[PageRead, dict[str, str]]] = [(read, {}) for read in (*combined_reads.SHELL_READS, *get_shell_reads())]
    reads += [
        (read, {"organization_id": str(organization_id)})
        for organization_id in organization_ids for read in combined_reads.ORGANIZATION_SHELL_READS
    ]
    return Response(await combined_reads.run(request, db, reads), media_type="application/json")


def _organization_id(project_id: UUID, db: Session = Depends(get_db)) -> UUID:
    """The project's organisation.

    Raises:
        HTTPException: 404 for an unknown project.
    """
    return project_or_404(db, project_id).organization_id


@router.get(
    "/api/v1/projects/{project_id}/page-shell", response_model=CombinedReadOut,
    dependencies=[Depends(require_project_view_or_manage)],
)
async def read_project_page_shell(
    request: Request, project_id: UUID, organization_id: UUID = Depends(_organization_id), db: Session = Depends(get_db),
) -> Response:
    """What the application shell needs when a project is opened. A part the caller may not read is left out."""
    values = {"project_id": str(project_id), "organization_id": str(organization_id)}
    reads = [(read, values) for read in combined_reads.PROJECT_SHELL_READS]
    return Response(await combined_reads.run(request, db, reads), media_type="application/json")


@router.get(
    "/api/v1/projects/{project_id}/artefacts/{artefact_type}/{record_id}/page-panels", response_model=CombinedReadOut,
    dependencies=[Depends(require_project_view_or_manage)],
)
async def read_record_page_panels(
    request: Request, project_id: UUID, artefact_type: ArtefactType, record_id: UUID, db: Session = Depends(get_db),
) -> Response:
    """What a record's detail page needs beside the record itself: tags, places, links, watchers, review, end state and the
    cards modules add. A part the caller may not read, or that the record type does not have, is left out."""
    values = {
        "project_id": str(project_id), "artefact_type": artefact_type, "record_type": artefact_type,
        "record_id": str(record_id), "artefact_id": str(record_id), f"{artefact_type}_id": str(record_id),
    }
    reads = [
        (read, values) for read in (*combined_reads.RECORD_PAGE_READS, *get_record_page_reads())
        if not read.artefact_types or artefact_type in read.artefact_types
    ]
    return Response(await combined_reads.run(request, db, reads), media_type="application/json")
