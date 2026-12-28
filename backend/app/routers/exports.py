"""
Module: routers.exports

Asks for the export of a project or an organisation, which is downloaded at once when it is small and prepared in the
background when it is large.

Responsibilities:
- `POST /projects/{id}/exports` and `POST /orgs/{id}/exports`: decide, queue a large export and audit the request.

Design decisions:
- The addresses that answer with the file itself (`GET .../export`) stay as they are, for scripts and backups, and are what
  a small export is downloaded from. The waiting, download and deletion of a queued one are the `/report-runs` routes.
- Authorisation is that of the `GET` routes.

Dependencies: `services.export_jobs`, `services.report_run_jobs`.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models.enums import OrgRole
from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.schemas.report_run import ExportRequestOut, ReportRunOut
from app.services import export_jobs, report_run_jobs
from app.services.audit import log_event
from app.services.lookups import get_or_404
from app.services.rbac import require_org_role, require_project_manage

router = APIRouter(prefix="/api/v1", tags=["exports"])


def _request(
    db: Session, user: User, organization: Organization, project: Project | None, download_path: str,
) -> ExportRequestOut:
    """Queues the export when it is large, and says how it is delivered.

    Raises:
        HTTPException: 403 a credential limited to some projects, or `storage_quota_exceeded`; 429 too many files already being prepared.
    """
    if not export_jobs.is_large(db, organization.id, project.id if project else None):
        return ExportRequestOut(run=None, download_path=download_path)
    try:
        row, new = export_jobs.queue(db, user, organization, project)
    except report_run_jobs.TokenScopeError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    except report_run_jobs.StorageLimitError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, exc.detail) from exc
    except report_run_jobs.TooManyActiveRunsError as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc)) from exc
    if new:
        db.flush()
        log_event(
            db, entity_type="report_run", entity_id=row.id, action=f"{row.kind}_requested", actor_id=user.id,
            organization_id=organization.id, project_id=project.id if project else None,
        )
    db.commit()
    return ExportRequestOut(run=ReportRunOut.of(row), download_path=download_path)


@router.post("/projects/{project_id}/exports", response_model=ExportRequestOut)
def request_project_export(
    project: Project = Depends(require_project_manage), current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ExportRequestOut:
    """Asks for this project's export: prepared in the background when it is large, else ready to download at once.

    Raises:
        HTTPException: 403 without the right to manage the project, or `storage_quota_exceeded`; 429 too many files already being prepared.
    """
    organization = get_or_404(db, Organization, project.organization_id, "Organisation")
    return _request(db, current_user, organization, project, f"/api/v1/projects/{project.id}/export")


@router.post("/orgs/{organization_id}/exports", response_model=ExportRequestOut)
def request_organization_export(
    organization_id: UUID, current_user: User = Depends(require_org_role(OrgRole.ORG_ADMIN)), db: Session = Depends(get_db),
) -> ExportRequestOut:
    """Asks for this organisation's export: prepared in the background when it is large, else ready to download at once.

    Raises:
        HTTPException: 403 for anyone but an organisation administrator, or `storage_quota_exceeded`; 429 too many files already being prepared.
    """
    organization = get_or_404(db, Organization, organization_id, "Organisation")
    return _request(db, current_user, organization, None, f"/api/v1/orgs/{organization_id}/export")
