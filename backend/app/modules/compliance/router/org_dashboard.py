"""
Module: modules.compliance.router.org_dashboard

The organisation's project-compliance assignments and the organisation-wide rollup reads built on them: assign a
standard to a project (`create_project_compliance`), archive and unarchive an assignment, list every project-compliance
row, and the non-compliant requirements, pending approvals, outstanding required actions, expiring evidence, reviews
due, recent activity and report rollups across projects. They are one bucket because they share `_get_project_or_404`,
`_get_project_compliance_or_404` and `_projects_with` and the `ProjectCompliance` resource the assignment mutations manage.
"""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.database import get_db
from app.models.notification import NotificationType
from app.models.organization import Organization
from app.models.project import Project
from app.models.user import User
from app.modules.compliance.enums import ComplianceStandardVersionStatus
from app.modules.compliance.models import ComplianceEvidence, ProjectCompliance
from app.modules.compliance.report_files import ComplianceReportFormat, org_report_response
from app.modules.compliance.reports import collect_org_compliance_report, generate_org_compliance_csv, generate_org_compliance_pdf
from app.modules.compliance.router._shared import _get_version_or_404, _require_manage
from app.modules.compliance.schemas import (
    ComplianceRecentActivityOut,
    OrgExpiringEvidenceOut,
    OrgNonCompliantRequirementOut,
    OrgPendingApprovalOut,
    OrgReviewDueOut,
    OutstandingRequiredActionOut,
    ProjectComplianceCreate,
    ProjectComplianceOut,
    ProjectComplianceStatusOut,
)
from app.modules.compliance.service import (
    ComplianceVersionCache,
    build_evidence_out,
    build_review_out,
    build_status_out,
    get_effective_compliance_officers,
    list_expiring_or_expired_evidence,
    list_non_compliant_requirements_for_project,
    list_outstanding_required_actions_for_project,
    list_pending_approvals_for_project,
    list_recent_compliance_activity,
    list_reviews_due_for_project,
    materialize_assessment_rows,
)
from app.services import heavy_work, notifications
from app.services.audit import log_event

router = APIRouter(tags=["compliance-org-dashboard"])


def _get_project_or_404(db: Session, organization_id: UUID, project_id: UUID) -> Project:
    project = db.get(Project, project_id)
    if project is None or project.organization_id != organization_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found.")
    return project


def _get_project_compliance_or_404(
    db: Session, organization_id: UUID, project_id: UUID, project_compliance_id: UUID
) -> ProjectCompliance:
    _get_project_or_404(db, organization_id, project_id)
    project_compliance = db.get(ProjectCompliance, project_compliance_id)
    if project_compliance is None or project_compliance.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project compliance assignment not found.")
    return project_compliance


@router.post(
    "/projects/{project_id}/project-compliance", response_model=ProjectComplianceOut,
    status_code=status.HTTP_201_CREATED,
)
def create_project_compliance(
    organization_id: UUID, project_id: UUID, payload: ProjectComplianceCreate,
    current_user: User = Depends(_require_manage), db: Session = Depends(get_db),
):
    """Assigns a compliance standard version to a project (§7): a Compliance Manager decision (§26 does not list it for
    Project Managers or Compliance Officers). Only a `PUBLISHED` version may be assigned (409 otherwise). The full
    per-requirement and per-required-action assessment rows are materialised in the same transaction
    (`service.materialize_assessment_rows`).

    This is the administrative path (a Compliance Manager assigning on a project's behalf, or in bulk); the primary path
    is `project_router.create_project_compliance_self_service`, usable by a Project Manager."""
    _get_project_or_404(db, organization_id, project_id)
    _, version = _get_version_or_404(db, organization_id, payload.standard_id, payload.standard_version_id)
    if version.status != ComplianceStandardVersionStatus.ACTIVE:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Only a published standard version can be assigned to a project."
        )
    existing = db.scalar(
        select(ProjectCompliance.id).where(
            ProjectCompliance.project_id == project_id, ProjectCompliance.standard_version_id == version.id
        )
    )
    if existing is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This project is already assigned to this standard version.")

    project_compliance = ProjectCompliance(
        project_id=project_id, standard_version_id=version.id,
        assigned_at=datetime.now(UTC), assigned_by=current_user.id,
        target_compliance_date=payload.target_compliance_date,
    )
    db.add(project_compliance)
    db.flush()
    materialize_assessment_rows(db, project_compliance_id=project_compliance.id, standard_version_id=version.id)
    log_event(db, entity_type="project_compliance", entity_id=project_compliance.id, action="created",
              actor_id=current_user.id, organization_id=organization_id, project_id=project_id,
              detail={"standard_version_id": str(version.id)})
    for recipient_id in get_effective_compliance_officers(db, project_id):
        recipient = db.get(User, recipient_id)
        if recipient is None:
            continue
        notifications.notify(
            db, recipient, notification_type=NotificationType.COMPLIANCE_ASSIGNMENT_CREATED,
            title="New compliance assignment",
            body="This project was assigned to a compliance standard and needs assessment to begin.",
            project_id=project_id, entity_type="project_compliance", entity_id=str(project_compliance.id),
            actor_id=current_user.id,
        )
    db.commit()
    db.refresh(project_compliance)
    return project_compliance


@router.get("/project-compliance", response_model=list[ProjectComplianceStatusOut])
def list_all_project_compliance(
    organization_id: UUID, include_archived: bool = Query(False),
    current_user: User = Depends(_require_manage), db: Session = Depends(get_db),
):
    """Lists every `ProjectCompliance` assignment across this
    organisation's projects, each with its computed §20 overall status —
    the Compliance Manager's "View compliance across projects" capability
    (§26). Manage-gated, not view-gated: §26 lists this specifically under
    Compliance Manager, not under any project role or general org
    membership."""
    query = (
        select(ProjectCompliance)
        .join(Project, Project.id == ProjectCompliance.project_id)
        .where(Project.organization_id == organization_id)
    )
    if not include_archived:
        query = query.where(ProjectCompliance.is_archived.is_(False))
    assignments = db.scalars(query.order_by(ProjectCompliance.created_at, ProjectCompliance.id)).all()
    return [build_status_out(db, pc) for pc in assignments]


# The organisation-wide listings below are `_require_manage`-gated like `list_all_project_compliance`, not
# `_require_view`: §26 lists "View compliance across projects" under Compliance Manager, and §22's looser "Compliance
# Managers and authorised users" does not override §26, the module's authoritative RBAC section. Each iterates the
# organisation's projects that hold the rows it reads and calls the same per-project computation as `project_router`, so
# no business logic is duplicated between scopes and a project with nothing to report costs nothing.


def _projects_with(db: Session, organization_id: UUID, project_id_column: InstrumentedAttribute) -> list[Project]:
    """The organisation's projects that appear in `project_id_column`, in one query.

    Args:
        db: Active session (read only).
        organization_id: The organisation.
        project_id_column: The project column of the rows a listing reads (`ProjectCompliance.project_id` for what hangs
            off a compliance assignment, `ComplianceEvidence.project_id` for evidence).

    Returns:
        The projects, so a listing never queries a project that has nothing to report.
    """
    return list(db.scalars(
        select(Project)
        .where(Project.organization_id == organization_id, Project.id.in_(select(project_id_column)))
        .order_by(Project.name, Project.id)
    ).all())


@router.get("/non-compliant-requirements", response_model=list[OrgNonCompliantRequirementOut])
def list_org_non_compliant_requirements(
    organization_id: UUID, current_user: User = Depends(_require_manage), db: Session = Depends(get_db),
):
    """Every applicable, Non-Compliant requirement across every project in
    this organisation (§22's "identifying projects with Non-Compliant
    requirements" as its own drillable list, §23's related dashboard
    count)."""
    results: list[OrgNonCompliantRequirementOut] = []
    cache = ComplianceVersionCache(db)
    cache.preload_organization(organization_id)
    for project in _projects_with(db, organization_id, ProjectCompliance.project_id):
        for row in list_non_compliant_requirements_for_project(db, project_id=project.id, cache=cache):
            results.append(OrgNonCompliantRequirementOut(**row.model_dump(), project_id=project.id, project_name=project.name))
    return results


@router.get("/pending-approvals", response_model=list[OrgPendingApprovalOut])
def list_org_pending_approvals(
    organization_id: UUID, current_user: User = Depends(_require_manage), db: Session = Depends(get_db),
):
    """Every requirement currently `PENDING_APPROVAL` across every project
    in this organisation (§22's "compliance assessments awaiting approval",
    §23's related dashboard count)."""
    results: list[OrgPendingApprovalOut] = []
    cache = ComplianceVersionCache(db)
    cache.preload_organization(organization_id)
    for project in _projects_with(db, organization_id, ProjectCompliance.project_id):
        for row in list_pending_approvals_for_project(db, project_id=project.id, cache=cache):
            results.append(OrgPendingApprovalOut(**row.model_dump(), project_id=project.id, project_name=project.name))
    return results


@router.get("/outstanding-required-actions", response_model=list[OutstandingRequiredActionOut])
def list_org_outstanding_required_actions(
    organization_id: UUID, current_user: User = Depends(_require_manage), db: Session = Depends(get_db),
):
    """Every incomplete required-action assessment whose owning requirement
    is currently applicable, across every project in this organisation
    (§22's "identifying projects with outstanding Required Actions", §23's
    related dashboard count). `OutstandingRequiredActionOut` already
    carries `project_id`/`project_name` (see that schema's own docstring),
    so unlike the two endpoints above, no wrapping is needed here — this
    endpoint's response rows are identical in shape to `project_router.py::
    list_outstanding_required_actions`'s own, just gathered across every
    project rather than one."""
    results: list[OutstandingRequiredActionOut] = []
    cache = ComplianceVersionCache(db)
    cache.preload_organization(organization_id)
    for project in _projects_with(db, organization_id, ProjectCompliance.project_id):
        results.extend(list_outstanding_required_actions_for_project(db, project_id=project.id, cache=cache))
    return results


@router.get("/expiring-evidence", response_model=list[OrgExpiringEvidenceOut])
def list_org_expiring_evidence(
    organization_id: UUID, current_user: User = Depends(_require_manage), db: Session = Depends(get_db),
):
    """Every non-archived piece of evidence approaching or past its expiry,
    across every project in this organisation (§22's "identifying projects
    with expired evidence", §23's "projects with expired evidence" and
    "projects with evidence approaching expiry" — the frontend splits this
    one list by `validity_state` for those two separate counts rather than
    this endpoint offering two, mirroring how `compute_evidence_validity_
    state` already treats `EXPIRED`/`EXPIRING_SOON` as two values of one
    computed field, not two independently-queried concepts)."""
    results: list[OrgExpiringEvidenceOut] = []
    for project in _projects_with(db, organization_id, ComplianceEvidence.project_id):
        for evidence in list_expiring_or_expired_evidence(db, project_id=project.id):
            evidence_out = build_evidence_out(db, evidence)
            results.append(OrgExpiringEvidenceOut(**evidence_out.model_dump(), project_name=project.name))
    return results


@router.get("/reviews-due", response_model=list[OrgReviewDueOut])
def list_org_reviews_due(
    organization_id: UUID, include_upcoming: bool = Query(False),
    current_user: User = Depends(_require_manage), db: Session = Depends(get_db),
):
    """Scheduled compliance reviews across every project of the organisation (§22 "identifying projects with overdue
    compliance reviews"). With `include_upcoming=False` (the default) only due and overdue reviews are returned;
    `include_upcoming=true` also returns reviews not yet due, for §23's "Upcoming compliance deadlines/reviews" widget
    (see `service.list_reviews_due_for_project`). Returns one `OrgReviewDueOut` per (project, review) pair: a
    standard-level review due for three assigned projects appears three times, because it is an outstanding item on
    each project's record (unlike `recent-activity`, which is per audit event)."""
    results: list[OrgReviewDueOut] = []
    cache = ComplianceVersionCache(db)
    cache.preload_organization(organization_id)
    for project in _projects_with(db, organization_id, ProjectCompliance.project_id):
        for review in list_reviews_due_for_project(
            db, project_id=project.id, include_upcoming=include_upcoming, cache=cache,
        ):
            results.append(OrgReviewDueOut(project_id=project.id, project_name=project.name, review=build_review_out(db, review)))
    return results


@router.get("/recent-activity", response_model=list[ComplianceRecentActivityOut])
def list_org_recent_activity(
    organization_id: UUID, limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(_require_manage), db: Session = Depends(get_db),
):
    """The most recent compliance-assessment audit events across every
    project in this organisation (§23's "Recently changed compliance
    assessments")."""
    return list_recent_compliance_activity(db, organization_id=organization_id, limit=limit)


@router.get("/reports")
def get_org_compliance_report(
    organization_id: UUID, format: ComplianceReportFormat = Query(...), project_id: UUID | None = Query(None),
    standard_id: UUID | None = Query(None), standard_version_id: UUID | None = Query(None),
    requirement_id: UUID | None = Query(None),
    current_user: User = Depends(_require_manage), db: Session = Depends(get_db),
):
    """Generates the organisation-wide compliance roll-up (§29) in `format` (PDF, Word, OpenDocument text, HTML, CSV,
    Excel or OpenDocument spreadsheet). The PDF has one row per project and assigned standard version plus
    cross-project non-compliant, pending-approval and expiring-evidence appendices; the CSV has the same rows flat.
    Manage-gated like every organisation-wide aggregation (§26).

    `project_id`, `standard_id`, `standard_version_id` and `requirement_id` are optional scoping filters (see
    `collect_org_compliance_report`) passed by the Export triggers of `OrgComplianceStandardsPanel.tsx` and
    `OrgComplianceOutstandingPanel.tsx`."""
    org = db.get(Organization, organization_id)
    assert org is not None  # the route's manage gate has loaded it
    heavy_work.begin(organization_id, "report")
    data = collect_org_compliance_report(
        db, organization_id, project_id=project_id, standard_id=standard_id,
        standard_version_id=standard_version_id, requirement_id=requirement_id,
    )
    return org_report_response(
        format, org, data,
        pdf=lambda: generate_org_compliance_pdf(org.name, data),
        csv=lambda: generate_org_compliance_csv(data),
    )


@router.post(
    "/projects/{project_id}/project-compliance/{project_compliance_id}/archive",
    response_model=ProjectComplianceOut,
)
def archive_project_compliance(
    organization_id: UUID, project_id: UUID, project_compliance_id: UUID,
    current_user: User = Depends(_require_manage), db: Session = Depends(get_db),
):
    """Soft-archives a project's assignment to a standard, for when the project stops tracking compliance against it.
    Never a hard delete: the `ProjectComplianceRequirement` rows beneath carry assessment and audit history (§16)."""
    project_compliance = _get_project_compliance_or_404(db, organization_id, project_id, project_compliance_id)
    project_compliance.is_archived = True
    project_compliance.archived_at = datetime.now(UTC)
    project_compliance.archived_by = current_user.id
    log_event(db, entity_type="project_compliance", entity_id=project_compliance.id, action="archived",
              actor_id=current_user.id, organization_id=organization_id, project_id=project_id)
    db.commit()
    db.refresh(project_compliance)
    return project_compliance


@router.post(
    "/projects/{project_id}/project-compliance/{project_compliance_id}/unarchive",
    response_model=ProjectComplianceOut,
)
def unarchive_project_compliance(
    organization_id: UUID, project_id: UUID, project_compliance_id: UUID,
    current_user: User = Depends(_require_manage), db: Session = Depends(get_db),
):
    """Restores an archived project compliance assignment. Idempotent."""
    project_compliance = _get_project_compliance_or_404(db, organization_id, project_id, project_compliance_id)
    project_compliance.is_archived = False
    project_compliance.archived_at = None
    project_compliance.archived_by = None
    log_event(db, entity_type="project_compliance", entity_id=project_compliance.id, action="unarchived",
              actor_id=current_user.id, organization_id=organization_id, project_id=project_id)
    db.commit()
    db.refresh(project_compliance)
    return project_compliance
