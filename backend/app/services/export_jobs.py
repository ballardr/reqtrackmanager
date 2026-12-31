"""
Module: services.export_jobs

Project and organisation exports prepared in the background. A small export is downloaded at once; one large enough to keep
a person waiting, and a web worker occupied, is queued (`services.report_run_jobs`) and announced when it is ready.

Responsibilities:
- `is_large`: whether an export is prepared in the background.
- `build_project` / `build_organization`: the bundle, built the same way for a direct download and a job.
- `audit_download`: records a direct download.
- `queue`: adds the job, or returns the person's own job for the same export that is already waiting or being prepared.
- `KINDS`: the two kinds, with the access rules of the export routes.

Design decisions:
- Size is judged by the rows an export's time follows (`docs/performance.md`): audit events, which every record type and link
  writes, and requirement versions; and by the bytes of the attachments (for one project, those of its requirements, the
  only ones reached without asking every module). Counting costs up to three indexed statements; the limits are settings,
  so a faster or slower server can move them.
- The access rule at run and at download is the route's own (may manage the project; organisation administrator), so a file
  prepared before someone lost that right is no longer theirs to fetch.
- A stored export counts in the organisation's storage usage and is refused by its storage limit, as any stored file is
  (`report_run_jobs`). An export downloaded at once stores nothing, so the limit does not concern it.

Dependencies: `project_export`, `org_export`, `report_run_jobs`, `modules.registry`, `rbac`.
"""

from __future__ import annotations

import uuid
from typing import IO

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.audit import AuditEvent
from app.models.enums import OrgRole
from app.models.file import FileAsset, RequirementFile
from app.models.generated_report import (
    SCOPE_ORGANIZATION,
    SCOPE_PROJECT,
    STATUS_QUEUED,
    STATUS_RUNNING,
    GeneratedReport,
)
from app.models.organization import Organization
from app.models.project import Project
from app.models.requirement import Requirement, RequirementVersion
from app.models.user import User
from app.modules.registry import memoize_module_state
from app.modules.seams import BackgroundJobKind, JobFailure, JobOutput
from app.services import report_run_jobs
from app.services.audit import log_event
from app.services.downloads import filename_safe
from app.services.org_export import build_org_bundle
from app.services.project_export import build_project_bundle
from app.services.rbac import can_manage_project_settings, get_effective_org_roles, memoize_user_lookups

KIND_PROJECT = "project_export"
KIND_ORGANIZATION = "organization_export"

#: Longest one export may take before it is treated as stuck.
DEADLINE_SECONDS = 60 * 60
#: Largest stored export: the most one object upload may hold is 5 GiB.
MAX_OUTPUT_BYTES = 4 * 1024 * 1024 * 1024


def build_project(db: Session, project: Project, user: User) -> IO[bytes]:
    """The project's bundle. Each person, group, tag list and attachment set named on many records is read once."""
    with memoize_module_state(), memoize_user_lookups():
        return build_project_bundle(db, project, user)


def build_organization(db: Session, organization: Organization, user: User) -> IO[bytes]:
    """The organisation's bundle, with the same shared lookups across all its projects."""
    with memoize_module_state(), memoize_user_lookups():
        return build_org_bundle(db, organization, user)


def file_stem(name: str, fallback: str) -> str:
    """The download name of an export, without its extension."""
    return f"{filename_safe(name, fallback=fallback)}-export"


def audit_download(db: Session, user: User, organization_id: uuid.UUID, project_id: uuid.UUID | None, size: int) -> None:
    """Records an export answered directly, as the download of a queued one is recorded. Commits."""
    log_event(
        db, entity_type="project" if project_id else "organization", entity_id=project_id or organization_id,
        action=f"{KIND_PROJECT if project_id else KIND_ORGANIZATION}_downloaded", actor_id=user.id,
        organization_id=organization_id, project_id=project_id, detail={"bytes": size},
    )
    db.commit()


def is_large(db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None) -> bool:
    """Whether an export is prepared in the background instead of downloaded at once.

    Args:
        db: Active session.
        organization_id: The organisation.
        project_id: The project of a project export, or `None` for the whole organisation.

    Returns:
        True when its rows pass `EXPORT_BACKGROUND_ROWS` or its attachments pass `EXPORT_BACKGROUND_FILE_BYTES`.
    """
    settings = get_settings()
    versions = select(func.count()).select_from(RequirementVersion).join(
        Requirement, Requirement.id == RequirementVersion.requirement_id
    )
    events = select(func.count()).select_from(AuditEvent)
    size = select(func.coalesce(func.sum(FileAsset.size_bytes), 0))
    if project_id is None:
        projects = select(Project.id).where(Project.organization_id == organization_id)
        versions = versions.where(Requirement.project_id.in_(projects))
        events = events.where(AuditEvent.project_id.in_(projects))
        size = size.where(FileAsset.organization_id == organization_id)
    else:
        versions = versions.where(Requirement.project_id == project_id)
        events = events.where(AuditEvent.project_id == project_id)
        size = size.where(FileAsset.id.in_(
            select(RequirementFile.file_id).join(Requirement, Requirement.id == RequirementFile.requirement_id)
            .where(Requirement.project_id == project_id)
        ))
    if (db.scalar(events) or 0) + (db.scalar(versions) or 0) > settings.export_background_rows:
        return True
    return (db.scalar(size) or 0) > settings.export_background_file_bytes


def queue(db: Session, user: User, organization: Organization, project: Project | None) -> tuple[GeneratedReport, bool]:
    """Queues an export (the caller commits).

    Args:
        db: Active session.
        user: The requester, already authorised by the route.
        organization: The organisation.
        project: The project of a project export, or `None` for the whole organisation.

    Returns:
        The job, and whether it is new: the person's own waiting or running job for the same export is returned instead of a
        second one.

    Raises:
        report_run_jobs.TooManyActiveRunsError: The person already has as many active jobs as allowed.
        report_run_jobs.StorageLimitError: The organisation has no space left under its storage limit.
        report_run_jobs.TokenScopeError: The credential is limited to some projects and the export reaches beyond them.
    """
    report_run_jobs.check_token(db, project_id=project.id if project else None)
    kind = KIND_PROJECT if project is not None else KIND_ORGANIZATION
    active = db.scalar(
        select(GeneratedReport).where(
            GeneratedReport.requested_by == user.id, GeneratedReport.kind == kind,
            GeneratedReport.organization_id == organization.id,
            GeneratedReport.project_id == (project.id if project else None),
            GeneratedReport.status.in_((STATUS_QUEUED, STATUS_RUNNING)),
        ).order_by(GeneratedReport.created_at).limit(1)
    )
    if active is not None:
        return active, False
    return report_run_jobs.add_job(
        db, user, kind=kind, organization=organization, project=project,
        name=project.name if project else organization.name, fmt="zip",
    ), True


def _may_access(db: Session, user: User, row: GeneratedReport, organization: Organization) -> bool:
    if row.scope == SCOPE_ORGANIZATION:
        return OrgRole.ORG_ADMIN in get_effective_org_roles(db, user.id, organization.id)
    project = db.get(Project, row.project_id) if row.project_id else None
    return project is not None and can_manage_project_settings(db, user, project)


def _run(db: Session, row: GeneratedReport, user: User, organization: Organization) -> JobOutput:
    if row.scope == SCOPE_PROJECT:
        project = db.get(Project, row.project_id) if row.project_id else None
        if project is None:
            raise JobFailure("The project no longer exists.")
        return JobOutput(build_project(db, project, user), "zip", file_stem(project.name, "project"))
    return JobOutput(build_organization(db, organization, user), "zip", file_stem(organization.name, "organization"))


def _again(db: Session, user: User, row: GeneratedReport) -> tuple[GeneratedReport, bool]:
    organization = db.get(Organization, row.organization_id)
    project = db.get(Project, row.project_id) if row.project_id else None
    if organization is None or (row.scope == SCOPE_PROJECT and project is None):
        raise report_run_jobs.RunNotAvailableError("What this export held no longer exists.")
    fresh, _ = queue(db, user, organization, project)
    return fresh, False


KINDS = tuple(
    BackgroundJobKind(
        key=key, noun="export", run=_run, may_access=_may_access, again=_again, deadline_seconds=DEADLINE_SECONDS,
        max_output_bytes=MAX_OUTPUT_BYTES, audited=True,
        too_large="The finished export is too large to keep. Export the projects one at a time.",
    )
    for key in (KIND_PROJECT, KIND_ORGANIZATION)
)
