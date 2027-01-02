"""
Module: modules.compliance.service

Business logic of the Compliance Module's assessment layer (§9, §20), kept out of the routers so it is testable and
shared (the approval workflow and scheduled reviews need an assignment's overall state as the assessment layer does).

Responsibilities:
- `resolve_applicability_for_version`: §9's hierarchical applicability for a version's whole requirement tree in one
  pass (explicit, inherited or overridden). Never stored.
- `materialize_assessment_rows`: one `ProjectComplianceRequirement` per requirement and one
  `ComplianceRequiredActionAssessment` per required action of a new `ProjectCompliance`.
- `summarize_project_compliance`: §20's overall status rule.
- `compute_evidence_validity_state` / `build_evidence_out` (§14): the valid, expiring or expired derivation.
- `advance_approval_state_on_assessment` / `invalidate_approval_if_in_flight` (§12, §16, §27): the `approval_state`
  transitions outside the explicit submit, approve and reject actions (which stay inline in `project_router`); a fresh
  assessment and any other material change transition differently.
- `compute_review_schedule_state` / `build_review_out` / `complete_review` (§17): the computed upcoming, due or overdue
  state of a `SCHEDULED` review, the response builder, and the next-cycle row when `recurrence_days` is set.
- `get_effective_compliance_officers` / `get_effective_compliance_managers` (§18): notification recipients. They are
  not an authorization check (RBAC stays `require_module_role`), so a missed edge case is a missed notification, not a
  security gap.
- `diff_standard_versions` / `build_diff_out` (§27): the added, removed, modified, replaced and re-mapped derivation
  between two versions of a standard, walking `ComplianceRequirement.cloned_from_requirement_id` lineage and
  `ComplianceRequirementMapping` links.
- `migrate_project_compliance` / `build_migration_result_out` (§27): the user-triggered version migration; it carries
  forward only assessments of content-identical, lineage-matched requirements, downgrading `APPROVED` and
  `PENDING_APPROVAL` through `invalidate_approval_if_in_flight`.
- `seed_compliance_action_types`: the default action types of a new organisation.
- `get_latest_published_version` / `reconcile_standard_applicability` / `reconcile_new_project_for_all_standards`
  (§3, §7): the "applies to all projects by default, except..." mode materialises a real `ProjectCompliance` for every
  current, non-archived, non-excluded project (`_reconcile_one_project` has the per-project rule).

External dependencies: `app.modules.compliance.models`, `.enums`, SQLAlchemy.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.audit import AuditEvent
from app.models.enums import PermissionLevel
from app.models.project import Project
from app.modules.compliance.enums import (
    ComplianceApplicability,
    ComplianceApplicabilitySource,
    ComplianceApprovalState,
    ComplianceEvidenceValidityState,
    ComplianceReviewOutcome,
    ComplianceReviewStatus,
    ComplianceStandardApplicabilityDefault,
    ComplianceStandardVersionStatus,
    ComplianceStatus,
)
from app.modules.compliance.models import (
    ARTEFACT_TYPE_COMPLIANCE_REQUIREMENT,
    ARTEFACT_TYPE_EVIDENCE,
    ARTEFACT_TYPE_PROJECT_COMPLIANCE_REQUIREMENT,
    ARTEFACT_TYPE_REQUIRED_ACTION_ASSESSMENT,
    ComplianceActionTypeDefinition,
    ComplianceEvidence,
    ComplianceEvidenceFile,
    ComplianceMappingRelationshipTypeDefinition,
    ComplianceRequiredAction,
    ComplianceRequiredActionAssessment,
    ComplianceRequirement,
    ComplianceRequirementMapping,
    ComplianceReview,
    ComplianceReviewEvidenceLink,
    ComplianceStandard,
    ComplianceStandardDefaultExclusion,
    ComplianceStandardVersion,
    ProjectCompliance,
    ProjectComplianceRequirement,
)
from app.modules.compliance.schemas import (
    AddedRequirementOut,
    ComplianceEvidenceOut,
    ComplianceRecentActivityOut,
    ComplianceRequiredActionAssessmentOut,
    ComplianceRequirementSummaryOut,
    ComplianceReviewOut,
    ComplianceStandardOut,
    ModifiedRequirementOut,
    NonCompliantRequirementOut,
    OutstandingRequiredActionOut,
    PendingApprovalOut,
    ProjectComplianceMigrationRequirementImpact,
    ProjectComplianceMigrationResultOut,
    ProjectComplianceOut,
    ProjectComplianceRequirementOut,
    ProjectComplianceStatusOut,
    RemappedRequirementOut,
    RemovedRequirementOut,
    ReplacedRequirementOut,
    StandardVersionDiffOut,
)
from app.modules.registry import dropped_states
from app.schemas.principal import PrincipalOut
from app.services import relationships
from app.services.client_date import effective_today
from app.services.ended_filter import live_flat
from app.services.lookups import get_or_404, project_or_404
from app.services.permissions import encode_permission
from app.services.principals import principal_labels, principal_ref

# Resolved display data for principals, keyed by `(type, id)` (`services.principals.principal_labels`).
PrincipalLabels = dict[tuple[str, uuid.UUID], PrincipalOut]


def principal_labels_for(db: Session, rows: Sequence[Any], field: str) -> PrincipalLabels:
    """Display data for the `field` principal (`owner`, `assignee`) of every row in `rows`, in one batch."""
    return principal_labels(db, [principal_ref(getattr(r, f"{field}_type"), getattr(r, f"{field}_id")) for r in rows])


def principal_of(labels: PrincipalLabels, row: Any, field: str) -> PrincipalOut | None:
    """The resolved `field` principal of `row`, or None when the field is empty."""
    principal_id = getattr(row, f"{field}_id")
    return None if principal_id is None else labels[(getattr(row, f"{field}_type"), principal_id)]


def standards_to_out(db: Session, standards: Sequence[ComplianceStandard]) -> list[ComplianceStandardOut]:
    """Builds the responses for many standards, resolving every owner in one batch."""
    labels = principal_labels_for(db, standards, "owner")
    return [
        ComplianceStandardOut(
            id=s.id, organization_id=s.organization_id, reference=s.reference, name=s.name,
            description=s.description, issuing_organisation=s.issuing_organisation,
            owner=labels[(s.owner_type, s.owner_id)], creator_id=s.creator_id, is_withdrawn=s.is_withdrawn,
            withdrawn_at=s.withdrawn_at, withdrawn_by=s.withdrawn_by, applicability_default=s.applicability_default,
            created_at=s.created_at, updated_at=s.updated_at,
        )
        for s in standards
    ]


def standard_to_out(db: Session, standard: ComplianceStandard) -> ComplianceStandardOut:
    """Builds the response for one standard (see `standards_to_out`)."""
    return standards_to_out(db, [standard])[0]


def assessments_to_out(
    db: Session, assessments: Sequence[ComplianceRequiredActionAssessment]
) -> list[ComplianceRequiredActionAssessmentOut]:
    """Builds the responses for many required-action assessments, resolving every assignee in one batch."""
    labels = principal_labels_for(db, assessments, "assignee")
    return [
        ComplianceRequiredActionAssessmentOut(
            id=a.id, project_compliance_requirement_id=a.project_compliance_requirement_id,
            required_action_id=a.required_action_id, assignee=principal_of(labels, a, "assignee"),
            due_date=a.due_date, is_completed=a.is_completed, completed_at=a.completed_at,
            completed_by=a.completed_by, notes=a.notes, created_at=a.created_at, updated_at=a.updated_at,
        )
        for a in assessments
    ]


def assessment_to_out(db: Session, assessment: ComplianceRequiredActionAssessment) -> ComplianceRequiredActionAssessmentOut:
    """Builds the response for one required-action assessment (see `assessments_to_out`)."""
    return assessments_to_out(db, [assessment])[0]


ApplicabilityResolution = dict[uuid.UUID, tuple[ComplianceApplicability, ComplianceApplicabilitySource]]

# Fine-Grained Access Control permission atoms: the constants this module's four `ModuleRoleDefinition`s declare through
# `permissions` (`module.py`) and that `create_evidence`, `update_evidence` (`project_router/evidence.py`) and
# `update_requirement` (`router/version_requirements.py`) check through `require_permission`, declared once here and
# imported by both.
#
# `COMPLIANCE_STANDARD_CONTENT_MANAGE_PERMISSION` and `_APPROVE_BASELINE_PERMISSION` reuse the
# `project_compliance_requirement` artefact type for a standard's own catalogue content rather than adding a fourth
# linkable type that no `ArtefactLink` would point at (**Decided by: Agent**, see `docs/decisions.md`). The `MANAGE` and
# `APPROVE_BASELINE` levels still separate editing draft content from publishing or retiring a version; only the
# permission picker's artefact-type label reads "project_compliance_requirement".
COMPLIANCE_CLAUSE_VIEW_PERMISSION = encode_permission(ARTEFACT_TYPE_COMPLIANCE_REQUIREMENT, PermissionLevel.VIEW.value)
COMPLIANCE_EVIDENCE_VIEW_PERMISSION = encode_permission(ARTEFACT_TYPE_EVIDENCE, PermissionLevel.VIEW.value)
COMPLIANCE_EVIDENCE_PROPOSE_CREATE_PERMISSION = encode_permission(ARTEFACT_TYPE_EVIDENCE, PermissionLevel.PROPOSE_CREATE.value)
COMPLIANCE_MODULE_KEY = "compliance"
COMPLIANCE_EVIDENCE_MANAGE_PERMISSION = encode_permission(ARTEFACT_TYPE_EVIDENCE, PermissionLevel.MANAGE.value)
COMPLIANCE_REQUIREMENT_VIEW_PERMISSION = encode_permission(ARTEFACT_TYPE_PROJECT_COMPLIANCE_REQUIREMENT, PermissionLevel.VIEW.value)
COMPLIANCE_REQUIREMENT_PROPOSE_CREATE_PERMISSION = encode_permission(
    ARTEFACT_TYPE_PROJECT_COMPLIANCE_REQUIREMENT, PermissionLevel.PROPOSE_CREATE.value
)
COMPLIANCE_REQUIREMENT_MANAGE_PERMISSION = encode_permission(ARTEFACT_TYPE_PROJECT_COMPLIANCE_REQUIREMENT, PermissionLevel.MANAGE.value)
COMPLIANCE_REQUIREMENT_APPROVE_BASELINE_PERMISSION = encode_permission(
    ARTEFACT_TYPE_PROJECT_COMPLIANCE_REQUIREMENT, PermissionLevel.APPROVE_BASELINE.value
)
COMPLIANCE_ACTION_ASSESSMENT_VIEW_PERMISSION = encode_permission(ARTEFACT_TYPE_REQUIRED_ACTION_ASSESSMENT, PermissionLevel.VIEW.value)
COMPLIANCE_ACTION_ASSESSMENT_MANAGE_PERMISSION = encode_permission(
    ARTEFACT_TYPE_REQUIRED_ACTION_ASSESSMENT, PermissionLevel.MANAGE.value
)

# Aliases for the entity-scoped (`entity_scope="standard"`) call site in `router/version_requirements.py`, named for what
# it means ("this standard's own content"); they equal the `COMPLIANCE_REQUIREMENT_*` constants above because there is no
# separate artefact type to derive a distinct atom from.
COMPLIANCE_STANDARD_CONTENT_MANAGE_PERMISSION = COMPLIANCE_REQUIREMENT_MANAGE_PERMISSION
COMPLIANCE_STANDARD_CONTENT_APPROVE_BASELINE_PERMISSION = COMPLIANCE_REQUIREMENT_APPROVE_BASELINE_PERMISSION

# Mirrors `services.definitions.DEFAULT_ACTION_TYPES`; the names match `backend/scripts/seed_demo_data.py`.
DEFAULT_COMPLIANCE_ACTION_TYPES: list[str] = ["Document Review", "Test"]


def seed_compliance_action_types(db: Session, organization_id: uuid.UUID) -> None:
    """Adds the default `ComplianceActionTypeDefinition` rows for a new organisation (not committed: the caller owns the
    transaction).

    Called at organisation-creation time (`on_org_created`), not on module enablement: `ModuleDefinition` has no "on
    enable" callback, and organisation creation is the one deterministic point that cannot race or double-seed."""
    for i, name in enumerate(DEFAULT_COMPLIANCE_ACTION_TYPES):
        db.add(ComplianceActionTypeDefinition(organization_id=organization_id, name=name, sort_order=i))


def has_assignable_standard(db: Session, organization_id: uuid.UUID) -> bool:
    """Whether `organization_id` has at least one `PUBLISHED` compliance standard version, i.e. anything a project could
    be assigned. `ModuleDefinition.project_nav_visible` uses it to hide the project's Compliance nav entry rather than
    show an empty "assign a standard" screen; a `DRAFT`-only standard has nothing assignable.

    Args:
        db: An active database session.
        organization_id: The organisation to check.

    Returns:
        `True` if at least one of the organisation's standards has a `PUBLISHED` version.
    """
    return (
        db.scalar(
            select(ComplianceStandardVersion.id)
            .join(ComplianceStandard, ComplianceStandard.id == ComplianceStandardVersion.standard_id)
            .where(
                ComplianceStandard.organization_id == organization_id,
                ComplianceStandardVersion.status == ComplianceStandardVersionStatus.ACTIVE,
            )
            .limit(1)
        )
        is not None
    )


# --- applicability defaults, exceptions, PM assignment -------------


def get_latest_published_version(db: Session, standard_id: uuid.UUID) -> ComplianceStandardVersion | None:
    """The highest-`version_number` `PUBLISHED` version of `standard_id`, or
    `None` if it has none — what `reconcile_standard_applicability` (below)
    always assigns a reconciled project to. Deliberately re-evaluated fresh
    every time reconciliation runs (standard flipped to "applies to all," a
    new project created, a project un-excluded) rather than pinned once at
    the moment `applicability_default` was first set — see `models.py`'s
    applicability defaults design decisions for why."""
    return db.scalar(
        select(ComplianceStandardVersion)
        .where(
            ComplianceStandardVersion.standard_id == standard_id,
            ComplianceStandardVersion.status == ComplianceStandardVersionStatus.ACTIVE,
        )
        .order_by(ComplianceStandardVersion.version_number.desc())
        .limit(1)
    )


def _reconcile_one_project(
    db: Session, *, project: Project, standard: ComplianceStandard, actor_id: uuid.UUID
) -> ProjectCompliance | None:
    """The single-project reconciliation step both `reconcile_standard_
    applicability` (every project in the org, standard-flip/un-exclude
    case) and the `on_project_created` hook (one new project, every
    `applies_to_all_projects` standard in its org) share.

    Never creates a *second* live assignment for a project that already
    tracks this standard via any of its versions (whether that row came
    from a Project-Manager self-service assignment, a Compliance-Manager
    manual assignment, or a prior reconciliation pass) — only fills the
    gap for a project with none. When this standard's latest published
    version was previously assigned to this exact project and then
    archived (the exclusion-list convention, `models.py:730-735`'s soft-
    delete), that same row is unarchived and reused rather than a second
    row being created for the same `(project_id, standard_version_id)`
    pair — both because the database's own uniqueness constraint on that
    pair would otherwise reject a fresh insert, and because reusing it
    restores the project's own prior assessment/audit history rather than
    starting a second, disconnected one.

    Returns the created-or-reactivated `ProjectCompliance` row, or `None`
    if nothing changed (already tracked, or the standard has no published
    version to reconcile against yet). Does not commit — callers commit as
    part of their own single transaction.
    """
    latest_version = get_latest_published_version(db, standard.id)
    if latest_version is None:
        return None

    version_ids = db.scalars(  # query-order-ok: only builds an id filter
        select(ComplianceStandardVersion.id).where(ComplianceStandardVersion.standard_id == standard.id)
    ).all()
    already_tracked = db.scalar(
        select(ProjectCompliance.id).where(
            ProjectCompliance.project_id == project.id,
            ProjectCompliance.standard_version_id.in_(version_ids),
            ProjectCompliance.is_archived.is_(False),
        )
    )
    if already_tracked is not None:
        return None

    existing_same_version = db.scalar(
        select(ProjectCompliance).where(
            ProjectCompliance.project_id == project.id, ProjectCompliance.standard_version_id == latest_version.id
        )
    )
    if existing_same_version is not None:
        # An active row for this pair would have matched `already_tracked`, so this one is archived; reuse it to keep
        # the `(project_id, standard_version_id)` uniqueness.
        existing_same_version.is_archived = False
        existing_same_version.archived_at = None
        existing_same_version.archived_by = None
        return existing_same_version

    project_compliance = ProjectCompliance(
        project_id=project.id, standard_version_id=latest_version.id,
        assigned_at=datetime.now(UTC), assigned_by=actor_id,
    )
    db.add(project_compliance)
    db.flush()
    materialize_assessment_rows(db, project_compliance_id=project_compliance.id, standard_version_id=latest_version.id)
    return project_compliance


def reconcile_standard_applicability(
    db: Session, *, standard: ComplianceStandard, actor_id: uuid.UUID
) -> list[ProjectCompliance]:
    """Reconciles every current, non-archived, non-excluded project in
    `standard.organization_id` against `standard` — called when
    a standard is switched to `APPLIES_TO_ALL_PROJECTS` and when a project
    is removed from its exclusion list (both a "make reality match the
    declared default" event). A project already tracking this standard, or
    named in its exclusion list, is left untouched — see `_reconcile_one_
    project`'s own docstring for the exact per-project rule.

    Returns every `ProjectCompliance` row this call newly created or
    reactivated (for the caller to log/notify per row) — does not commit.
    """
    excluded_project_ids = set(
        db.scalars(
            select(ComplianceStandardDefaultExclusion.project_id).where(
                ComplianceStandardDefaultExclusion.standard_id == standard.id
            )
        ).all()
    )
    projects = db.scalars(
        select(Project)
        .where(Project.organization_id == standard.organization_id, Project.is_archived.is_(False))
        .order_by(Project.name, Project.id)
    ).all()
    reconciled: list[ProjectCompliance] = []
    for project in projects:
        if project.id in excluded_project_ids:
            continue
        result = _reconcile_one_project(db, project=project, standard=standard, actor_id=actor_id)
        if result is not None:
            reconciled.append(result)
    return reconciled


def reconcile_new_project_for_all_standards(
    db: Session, *, project: Project, actor_id: uuid.UUID
) -> list[ProjectCompliance]:
    """The `on_project_created` half of the applicability-default reconciliation — called
    once, right after a brand-new `Project` row is flushed
    (`app.routers.projects.create_project`, via the generic `ModuleDefinition.
    on_project_created` hook, never a direct import), for every non-archived
    `APPLIES_TO_ALL_PROJECTS` standard in the new project's own organisation.
    A freshly created project can never already be in a standard's exclusion
    list (it didn't exist yet), so this never needs to check one — but does
    reuse `_reconcile_one_project`'s own "already tracked" guard, which is
    always false for a brand-new project's very first reconciliation pass
    but keeps this function symmetrical with `reconcile_standard_
    applicability` rather than duplicating a narrower version of the same
    rule. Does not commit.
    """
    standards = db.scalars(
        select(ComplianceStandard).where(
            ComplianceStandard.organization_id == project.organization_id,
            ComplianceStandard.applicability_default == ComplianceStandardApplicabilityDefault.APPLIES_TO_ALL_PROJECTS,
            ComplianceStandard.is_withdrawn.is_(False),
        ).order_by(ComplianceStandard.reference, ComplianceStandard.id)
    ).all()
    reconciled: list[ProjectCompliance] = []
    for standard in standards:
        result = _reconcile_one_project(db, project=project, standard=standard, actor_id=actor_id)
        if result is not None:
            reconciled.append(result)
    return reconciled


def resolve_applicability_for_version(
    requirements: list[ComplianceRequirement],
    pcr_by_requirement_id: dict[uuid.UUID, ProjectComplianceRequirement],
) -> ApplicabilityResolution:
    """Resolves effective applicability + its source for every requirement
    in one standard version's tree, in a single pass (§9's "Hierarchical
    Applicability").

    Rule, applied per requirement, root-to-leaf:
    - If this row has its own `explicit_applicability`:
      - If the nearest resolved ancestor is effectively `NOT_APPLICABLE`
        and this row's explicit value is `APPLICABLE`, the effective value
        is `APPLICABLE` with source `OVERRIDDEN` (§9: "Child requirements
        may be individually overridden where the standard/process
        permits this").
      - Otherwise the effective value is this row's own explicit value,
        with source `EXPLICIT` (covers both "no conflicting NA ancestor"
        and "explicitly NOT_APPLICABLE with no ancestor override to
        speak of").
    - If this row has no explicit decision (`None`):
      - If the nearest resolved ancestor is effectively `NOT_APPLICABLE`,
        the effective value is `NOT_APPLICABLE` with source `INHERITED`
        (§9: "Parent marked Not Applicable -> child requirements are
        automatically considered Not Applicable").
      - Otherwise the effective value defaults to `APPLICABLE`, with
        source `EXPLICIT` — the ordinary, undecorated default; see
        `ComplianceApplicabilitySource`'s own docstring for why this
        shares a bucket with an actively-confirmed `APPLICABLE`.
    A requirement with no `ProjectComplianceRequirement` row at all (should
    not happen once materialisation has run, but handled defensively) is
    treated the same as one with `explicit_applicability=None`.

    Args:
        requirements: Every `ComplianceRequirement` in one standard
            version (any order — parent/child order is resolved
            internally via `parent_requirement_id`, not list order).
        pcr_by_requirement_id: This project's `ProjectComplianceRequirement`
            row for each requirement, keyed by `requirement_id`.

    Returns:
        A dict from `requirement_id` to `(effective_applicability, source)`,
        one entry per requirement given.
    """
    by_id = {r.id: r for r in requirements}
    resolved: ApplicabilityResolution = {}

    def _resolve(requirement_id: uuid.UUID) -> tuple[ComplianceApplicability, ComplianceApplicabilitySource]:
        if requirement_id in resolved:
            return resolved[requirement_id]

        requirement = by_id[requirement_id]
        pcr = pcr_by_requirement_id.get(requirement_id)
        explicit = pcr.explicit_applicability if pcr is not None else None

        parent_id = requirement.parent_requirement_id
        parent_effective = (
            _resolve(parent_id)[0] if parent_id is not None and parent_id in by_id
            else ComplianceApplicability.APPLICABLE
        )

        if explicit is not None:
            if (
                parent_effective == ComplianceApplicability.NOT_APPLICABLE
                and explicit == ComplianceApplicability.APPLICABLE
            ):
                result = (ComplianceApplicability.APPLICABLE, ComplianceApplicabilitySource.OVERRIDDEN)
            else:
                result = (explicit, ComplianceApplicabilitySource.EXPLICIT)
        elif parent_effective == ComplianceApplicability.NOT_APPLICABLE:
            result = (ComplianceApplicability.NOT_APPLICABLE, ComplianceApplicabilitySource.INHERITED)
        else:
            result = (ComplianceApplicability.APPLICABLE, ComplianceApplicabilitySource.EXPLICIT)

        resolved[requirement_id] = result
        return result

    for requirement_id in by_id:
        _resolve(requirement_id)
    return resolved


def materialize_assessment_rows(
    db: Session, *, project_compliance_id: uuid.UUID, standard_version_id: uuid.UUID
) -> None:
    """Creates one `ProjectComplianceRequirement` per `ComplianceRequirement`
    in `standard_version_id`, and one `ComplianceRequiredActionAssessment`
    per `ComplianceRequiredAction` under each of those requirements — the
    full, one-time materialisation a new `ProjectCompliance` assignment
    needs (see `models.py`'s own docstring for why this happens once, in
    full, rather than lazily: a published version's requirement/required-
    action set is immutable, so there is nothing to reconcile later).

    Every row starts at its column defaults (`NOT_STARTED`/`None`
    explicit applicability/`NEEDS_ASSESSMENT` approval/not completed) — this
    function does not accept or infer any initial values.
    """
    requirements = db.scalars(
        select(ComplianceRequirement)
        .where(ComplianceRequirement.standard_version_id == standard_version_id)
        .order_by(ComplianceRequirement.sort_order, ComplianceRequirement.id)
    ).all()
    for requirement in requirements:
        pcr = ProjectComplianceRequirement(project_compliance_id=project_compliance_id, requirement_id=requirement.id)
        db.add(pcr)
        db.flush()

        required_actions = db.scalars(
            select(ComplianceRequiredAction)
            .where(ComplianceRequiredAction.requirement_id == requirement.id)
            .order_by(ComplianceRequiredAction.sort_order, ComplianceRequiredAction.id)
        ).all()
        for action in required_actions:
            db.add(
                ComplianceRequiredActionAssessment(
                    project_compliance_requirement_id=pcr.id, required_action_id=action.id
                )
            )


class ProjectComplianceStatusSummary:
    """Plain data holder for `summarize_project_compliance`'s result —
    field names match `schemas.ProjectComplianceStatusOut` exactly so a
    router can build that response with `**summary.__dict__` plus the
    handful of assignment-identifying fields the summary itself doesn't
    carry (project id, standard id/reference/name, version id/label,
    target date, assigned_at)."""

    def __init__(
        self,
        *,
        total_requirements: int,
        applicable_count: int,
        not_applicable_count: int,
        counts_by_status: dict[str, int],
        compliance_percentage: float,
        has_non_compliant: bool,
        not_yet_assessed: bool,
        overall_compliance_state: Literal["compliant", "non_compliant", "in_progress", "not_applicable"],
        overall_approval_state: ComplianceApprovalState,
    ) -> None:
        self.total_requirements = total_requirements
        self.applicable_count = applicable_count
        self.not_applicable_count = not_applicable_count
        self.counts_by_status = counts_by_status
        self.compliance_percentage = compliance_percentage
        self.has_non_compliant = has_non_compliant
        self.not_yet_assessed = not_yet_assessed
        self.overall_compliance_state = overall_compliance_state
        self.overall_approval_state = overall_approval_state


_APPROVAL_STATE_PRECEDENCE: tuple[ComplianceApprovalState, ...] = (
    ComplianceApprovalState.REJECTED,
    ComplianceApprovalState.PENDING_APPROVAL,
    ComplianceApprovalState.ASSESSED,
    ComplianceApprovalState.NEEDS_ASSESSMENT,
    ComplianceApprovalState.APPROVED,
)


def _aggregate_approval_state(states: list[ComplianceApprovalState]) -> ComplianceApprovalState:
    """Reduces every applicable requirement's own `approval_state` to one
    overall value, by precedence — the state needing the most attention
    wins, so the overall value is `APPROVED` only when *every* applicable
    row is `APPROVED` (§20: "A project may have 100% compliant requirements
    but still have an overall status of 'Pending Approval'" — the same
    "worst wins" principle applied generically across every
    `ComplianceApprovalState` member, not just that one example pairing).
    Only the approval workflow moves a row off `NEEDS_ASSESSMENT` — see
    `models.py`'s own docstring.
    """
    if not states:
        return ComplianceApprovalState.NEEDS_ASSESSMENT
    present = set(states)
    for candidate in _APPROVAL_STATE_PRECEDENCE:
        if candidate in present:
            return candidate
    return ComplianceApprovalState.NEEDS_ASSESSMENT


def summarize_project_compliance(
    pcrs: list[ProjectComplianceRequirement],
    applicability: ApplicabilityResolution,
) -> ProjectComplianceStatusSummary:
    """§20's "Overall Project Compliance Status":

    - `total_requirements`: every `ProjectComplianceRequirement` row, applicable or not.
    - `not_applicable_count` / `applicable_count`: partition by effective applicability (§9).
    - `counts_by_status`: a count per `ComplianceStatus` among applicable rows only (§20: Not Applicable requirements do
      not count against the percentage).
    - `compliance_percentage`: `compliant / applicable * 100` to one decimal place; `100.0` when nothing is applicable
      (nothing can be non-compliant).
    - `has_non_compliant`: whether any applicable row is `NON_COMPLIANT`, shown whatever the percentage (§20).
    - `not_yet_assessed`: `True` when at least one requirement is applicable and every applicable one is `NOT_STARTED`.
      A separate field, because a render driven by `has_non_compliant` alone would show "not assessed" like "compliant".
    - `overall_compliance_state`: `"not_applicable"` if nothing is applicable; else `"non_compliant"` if
      `has_non_compliant`; else `"compliant"` if every applicable row is `COMPLIANT`; else `"in_progress"` (including the
      all-`NOT_STARTED` case).
    - `overall_approval_state`: see `_aggregate_approval_state`; kept separate from the compliance state (§20).

    Args:
        pcrs: Every `ProjectComplianceRequirement` row of one `ProjectCompliance`.
        applicability: The assignment's resolved applicability map (`resolve_applicability_for_version`), keyed by
            `requirement_id`, with an entry for every row in `pcrs`.

    Returns:
        The computed summary.
    """
    counts_by_status: dict[str, int] = {s.value: 0 for s in ComplianceStatus}
    applicable_count = 0
    not_applicable_count = 0
    compliant_count = 0
    has_non_compliant = False
    approval_states: list[ComplianceApprovalState] = []

    for pcr in pcrs:
        effective, _source = applicability[pcr.requirement_id]
        if effective == ComplianceApplicability.NOT_APPLICABLE:
            not_applicable_count += 1
            continue
        applicable_count += 1
        counts_by_status[pcr.compliance_status.value] += 1
        if pcr.compliance_status == ComplianceStatus.COMPLIANT:
            compliant_count += 1
        if pcr.compliance_status == ComplianceStatus.NON_COMPLIANT:
            has_non_compliant = True
        approval_states.append(pcr.approval_state)

    compliance_percentage = 100.0 if applicable_count == 0 else round(compliant_count / applicable_count * 100, 1)
    not_yet_assessed = applicable_count > 0 and counts_by_status[ComplianceStatus.NOT_STARTED.value] == applicable_count

    overall_compliance_state: Literal["compliant", "non_compliant", "in_progress", "not_applicable"]
    if applicable_count == 0:
        overall_compliance_state = "not_applicable"
    elif has_non_compliant:
        overall_compliance_state = "non_compliant"
    elif compliant_count == applicable_count:
        overall_compliance_state = "compliant"
    else:
        overall_compliance_state = "in_progress"

    return ProjectComplianceStatusSummary(
        total_requirements=len(pcrs),
        applicable_count=applicable_count,
        not_applicable_count=not_applicable_count,
        counts_by_status=counts_by_status,
        compliance_percentage=compliance_percentage,
        has_non_compliant=has_non_compliant,
        not_yet_assessed=not_yet_assessed,
        overall_compliance_state=overall_compliance_state,
        overall_approval_state=_aggregate_approval_state(approval_states),
    )


def approval_moves(db: Session, project_id: uuid.UUID) -> Callable[[ProjectComplianceRequirement], list[str]]:
    """A function giving the approval states an assessment may move to in the project, resolved once however many assessments
    are asked (`services.lifecycles.lifecycle_for`).

    Args:
        db: The session (read only).
        project_id: The project of the assessments.

    Returns:
        `moves(pcr)`: the legal next approval states in path order.
    """
    from app.services.lifecycles import lifecycle_for, next_states  # deferred: it reads the registry

    resolved = lifecycle_for(db, project_id, ARTEFACT_TYPE_PROJECT_COMPLIANCE_REQUIREMENT)
    return lambda pcr: next_states(resolved, pcr.approval_state.value)


def build_requirement_out(
    pcr: ProjectComplianceRequirement, applicability: ApplicabilityResolution, moves: list[str] | None = None,
) -> ProjectComplianceRequirementOut:
    """Builds the response schema for one `ProjectComplianceRequirement`
    row, filling in its computed `effective_applicability`/
    `applicability_source` from an already-resolved `applicability` map
    (see `resolve_applicability_for_version`) — used by every `project_
    router.py` endpoint that returns one or more of these rows, so the
    "computed, not stored" fields are never built ad hoc per call site. `moves` are the approval states the row may
    move to (`approval_moves`), left empty by a caller that does not offer them."""
    effective, source = applicability[pcr.requirement_id]
    return ProjectComplianceRequirementOut(
        id=pcr.id,
        project_compliance_id=pcr.project_compliance_id,
        requirement_id=pcr.requirement_id,
        explicit_applicability=pcr.explicit_applicability,
        effective_applicability=effective,
        applicability_source=source,
        justification=pcr.justification,
        notes=pcr.notes,
        compliance_status=pcr.compliance_status,
        assessed_at=pcr.assessed_at,
        assessed_by=pcr.assessed_by,
        applicability_set_at=pcr.applicability_set_at,
        applicability_set_by=pcr.applicability_set_by,
        approval_state=pcr.approval_state,
        approval_decided_at=pcr.approval_decided_at,
        approval_decided_by=pcr.approval_decided_by,
        decision_note=pcr.decision_note,
        created_at=pcr.created_at,
        updated_at=pcr.updated_at,
        next_approval_states=moves or [],
    )


def load_pcrs_and_applicability(
    db: Session, *, project_compliance_id: uuid.UUID, standard_version_id: uuid.UUID,
    requirements: list[ComplianceRequirement] | None = None,
    pcrs: list[ProjectComplianceRequirement] | None = None,
) -> tuple[list[ProjectComplianceRequirement], ApplicabilityResolution]:
    """Loads every `ProjectComplianceRequirement` row for one assignment
    plus every `ComplianceRequirement` in its standard version, and
    resolves applicability across the whole tree in one pass (§9)  — the
    shared loading step every endpoint that needs a resolved applicability
    value goes through, whether it ultimately only needs one row's value
    or all of them: resolution is inherently whole-tree (a row's own
    effective value can depend on its ancestors' explicit decisions), so
    there is no cheaper "just this one row" query to make instead.

    `requirements`/`pcrs`, when given, are already loaded by the caller
    (e.g. from a `ComplianceVersionCache`), saving the queries."""
    if requirements is None:
        requirements = list(
            db.scalars(
                select(ComplianceRequirement)
                .where(ComplianceRequirement.standard_version_id == standard_version_id)
                .order_by(ComplianceRequirement.sort_order, ComplianceRequirement.id)
            ).all()
        )
    if pcrs is None:
        pcrs = list(
            db.scalars(
                select(ProjectComplianceRequirement)
                .where(ProjectComplianceRequirement.project_compliance_id == project_compliance_id)
                .order_by(ProjectComplianceRequirement.created_at, ProjectComplianceRequirement.id)
            ).all()
        )
    pcr_by_requirement_id = {pcr.requirement_id: pcr for pcr in pcrs}
    applicability = resolve_applicability_for_version(requirements, pcr_by_requirement_id)
    return pcrs, applicability


def build_status_out(db: Session, project_compliance: ProjectCompliance) -> ProjectComplianceStatusOut:
    """Builds the full §20 status summary response for one `ProjectCompliance`
    assignment. Used by both `router.py`'s cross-project listing (§26,
    Compliance Manager) and `project_router.py`'s per-project status
    endpoint (§20, the `compliance_get_project_status` MCP tool) — one
    calculation, two callers, never duplicated."""
    version = get_or_404(db, ComplianceStandardVersion, project_compliance.standard_version_id, "Compliance standard version")
    standard = get_or_404(db, ComplianceStandard, version.standard_id, "Compliance standard")
    project = project_or_404(db, project_compliance.project_id)
    pcrs, applicability = load_pcrs_and_applicability(
        db, project_compliance_id=project_compliance.id, standard_version_id=version.id
    )
    summary = summarize_project_compliance(pcrs, applicability)
    return ProjectComplianceStatusOut(
        project_compliance_id=project_compliance.id,
        project_id=project_compliance.project_id,
        project_name=project.name,
        standard_id=standard.id,
        standard_reference=standard.reference,
        standard_name=standard.name,
        standard_version_id=version.id,
        version_label=version.version_label,
        target_compliance_date=project_compliance.target_compliance_date,
        assigned_at=project_compliance.assigned_at,
        total_requirements=summary.total_requirements,
        applicable_count=summary.applicable_count,
        not_applicable_count=summary.not_applicable_count,
        counts_by_status=summary.counts_by_status,
        compliance_percentage=summary.compliance_percentage,
        has_non_compliant=summary.has_non_compliant,
        not_yet_assessed=summary.not_yet_assessed,
        overall_compliance_state=summary.overall_compliance_state,
        overall_approval_state=summary.overall_approval_state,
    )


# --- Approval / sign-off workflow -----------------------------------------

#: `approval_state` values a material change (an applicability change or a change to supporting evidence) downgrades to
#: `NEEDS_ASSESSMENT`: exactly `{PENDING_APPROVAL, APPROVED}` (see `invalidate_approval_if_in_flight`).
_IN_FLIGHT_APPROVAL_STATES = (ComplianceApprovalState.PENDING_APPROVAL, ComplianceApprovalState.APPROVED)


def _carried_approval_state(state: ComplianceApprovalState) -> ComplianceApprovalState:
    """The approval state a carried-forward assessment takes in a newer standard version: a Withdrawn one is no longer in
    force, and the new version has no withdrawal record, so it returns as Assessed."""
    return ComplianceApprovalState.ASSESSED if state == ComplianceApprovalState.WITHDRAWN else state


def advance_approval_state_on_assessment(pcr: ProjectComplianceRequirement) -> ComplianceApprovalState:
    """Applies §12/§16's assessment-side approval transition: performing a
    fresh compliance-status assessment (`project_router.py::update_
    requirement_assessment`) always moves `approval_state` to `ASSESSED`,
    from *any* prior state.

    This is deliberately unconditional, including from `APPROVED` — unlike
    `invalidate_approval_if_in_flight` below, which flags `REQUIRES_
    REASSESSMENT` for a change *not* accompanied by an actual reassessment.
    Landing an assessment endpoint's own effect on `NEEDS_ASSESSMENT`
    would be self-contradictory (that state means "a reassessment is still
    needed," but a reassessment was just performed) — `ASSESSED` is always
    the correct result here, satisfying §12's "must not simply remain
    'Approved'" for the assessment-change case specifically, and restarting
    the approval cycle (a new `submit-for-approval` is required before this
    row can be `APPROVED` again).

    Args:
        pcr: The row being reassessed. Mutated in place; caller commits.

    Returns:
        The `approval_state` value immediately before this call, for audit
        logging.
    """
    previous = pcr.approval_state
    pcr.approval_state = ComplianceApprovalState.ASSESSED
    return previous


def invalidate_approval_if_in_flight(pcr: ProjectComplianceRequirement) -> ComplianceApprovalState | None:
    """Applies §12/§16/§27's "material change without an accompanying
    reassessment" approval transition — used by `project_router.py::
    update_requirement_applicability` (when the applicability decision
    actually changes) and by the evidence endpoints (`archive_evidence`/
    `revalidate_evidence`, via `find_pcrs_linked_to_evidence` below) when a
    piece of evidence supporting an in-flight or decided approval is
    archived or revalidated.

    Rule: if `approval_state` is currently `PENDING_APPROVAL` or `APPROVED`,
    it moves to `NEEDS_ASSESSMENT` — a pending decision is no longer
    trustworthy once its underlying material changes, and an already-
    `APPROVED` row must not simply remain so (§12's explicit rule, §27's
    "material change... should identify whether reassessment/reapproval is
    required"). Every other state (`NEEDS_ASSESSMENT`, `ASSESSED`, `REJECTED`,
    already-`NEEDS_ASSESSMENT`) is left untouched — none of them
    represent a decision or pending decision that could be invalidated.

    Args:
        pcr: The row to check/mutate in place; caller commits.

    Returns:
        The `approval_state` value immediately before this call, if it was
        changed; `None` if no change was made (nothing to log).
    """
    if pcr.approval_state in _IN_FLIGHT_APPROVAL_STATES:
        previous = pcr.approval_state
        pcr.approval_state = ComplianceApprovalState.NEEDS_ASSESSMENT
        return previous
    return None


def find_pcrs_linked_to_evidence(db: Session, *, evidence_id: uuid.UUID) -> list[ProjectComplianceRequirement]:
    """Every `ProjectComplianceRequirement` that a piece of evidence
    supports — directly, or via one of its required-action assessments
    (`ComplianceRequiredActionAssessment.project_compliance_requirement_id`)
    — de-duplicated by id. Used by `archive_evidence`/`revalidate_evidence`
    to find every approval `invalidate_approval_if_in_flight` should be
    checked against when that evidence materially changes (§13's "a single
    piece of evidence should be capable of supporting multiple compliance
    requirements," extended to required actions of those requirements too).

    Reads via `services.relationships`: this evidence's own `ArtefactLink` rows as source replace the
    old dedicated `ComplianceEvidenceRequirementLink`/
    `ComplianceEvidenceActionLink` tables."""
    links = relationships.get_links_from(db, ARTEFACT_TYPE_EVIDENCE, evidence_id)
    direct_ids = {link.target_id for link in links if link.target_type == ARTEFACT_TYPE_PROJECT_COMPLIANCE_REQUIREMENT}
    action_assessment_ids = {
        link.target_id for link in links if link.target_type == ARTEFACT_TYPE_REQUIRED_ACTION_ASSESSMENT
    }
    via_action_ids = set()
    if action_assessment_ids:
        via_action_ids = set(
            db.scalars(  # query-order-ok: collected into a set
                select(ComplianceRequiredActionAssessment.project_compliance_requirement_id).where(
                    ComplianceRequiredActionAssessment.id.in_(action_assessment_ids)
                )
            ).all()
        )
    pcr_ids = direct_ids | via_action_ids
    if not pcr_ids:
        return []
    return list(
        db.scalars(
            select(ProjectComplianceRequirement)
            .where(ProjectComplianceRequirement.id.in_(pcr_ids))
            .order_by(ProjectComplianceRequirement.created_at, ProjectComplianceRequirement.id)
        ).all()
    )


# --- Evidence ------------------------------------------------------------

#: Days before `ComplianceEvidence.expiry_date` that evidence is reported `EXPIRING_SOON` rather than `VALID` (§14). A
#: constant because §14 names no lead time; it can become a setting if the notification sweeps (`scheduler.py`) need one.
EVIDENCE_EXPIRY_WARNING_DAYS = 30


def compute_evidence_validity_state(
    evidence: ComplianceEvidence, *, today: date | None = None
) -> ComplianceEvidenceValidityState:
    """Derives a `ComplianceEvidence` row's current validity (§14) from its
    `expiry_date` — never stored, so it can never drift out of date the
    way a cached/stored flag could (§14: "Expired evidence must not
    silently continue to be treated as valid").

    Rule:
    - No `expiry_date` at all -> `NO_EXPIRY` (nothing to ever warn about).
    - `expiry_date` already passed -> `EXPIRED`.
    - `expiry_date` within `EVIDENCE_EXPIRY_WARNING_DAYS` of today (inclusive)
      -> `EXPIRING_SOON`.
    - Otherwise -> `VALID`.

    Independent of `evidence.status` — a withdrawn (no-longer-applicable)
    row is still assigned a real validity state; see
    `ComplianceEvidenceValidityState`'s own docstring for why these are
    deliberately different questions. Callers that want to exclude
    withdrawn evidence from an "expiring/expired" listing (e.g.
    `list_expiring_or_expired_evidence` below) filter on `status`
    themselves, not by folding it into this function.

    Args:
        evidence: The row to evaluate.
        today: Overridable for tests; defaults to the real current date.

    Returns:
        The computed `ComplianceEvidenceValidityState`.
    """
    if evidence.expiry_date is None:
        return ComplianceEvidenceValidityState.NO_EXPIRY
    today = today or date.today()
    if evidence.expiry_date < today:
        return ComplianceEvidenceValidityState.EXPIRED
    if evidence.expiry_date <= today + timedelta(days=EVIDENCE_EXPIRY_WARNING_DAYS):
        return ComplianceEvidenceValidityState.EXPIRING_SOON
    return ComplianceEvidenceValidityState.VALID


def build_evidence_outs(db: Session, evidence_rows: list[ComplianceEvidence]) -> list[ComplianceEvidenceOut]:
    """`build_evidence_out` for many evidence rows, reading all their links in one statement (a list of 200 costs the
    same as a list of 2)."""
    links = relationships.get_links_from_many(db, ARTEFACT_TYPE_EVIDENCE, [e.id for e in evidence_rows])
    by_evidence: dict[uuid.UUID, list] = {}
    for link in links:
        by_evidence.setdefault(link.source_id, []).append(link)
    return [build_evidence_out(db, e, links=by_evidence.get(e.id, [])) for e in evidence_rows]


def build_evidence_out(db: Session, evidence: ComplianceEvidence, *, links: list | None = None) -> ComplianceEvidenceOut:
    """Builds the response schema for one `ComplianceEvidence` row,
    filling in its computed `validity_state` (`compute_evidence_validity_
    state`) and its current linked requirement/required-action-assessment
    ids (§13's multi-linkage) — used by every `project_router.py` endpoint
    that returns one or more evidence rows, so these two derived/joined
    fields are never built ad hoc per call site.

    Reads via `services.relationships` — see `find_pcrs_linked_to_evidence` above for the same
    replacement applied to a different query shape. `links` is the evidence's outgoing links when the caller
    already read them (`build_evidence_outs`); omitted, they are read here."""
    if links is None:
        links = relationships.get_links_from(db, ARTEFACT_TYPE_EVIDENCE, evidence.id)
    requirement_ids = [link.target_id for link in links if link.target_type == ARTEFACT_TYPE_PROJECT_COMPLIANCE_REQUIREMENT]
    action_ids = [
        link.target_id for link in links if link.target_type == ARTEFACT_TYPE_REQUIRED_ACTION_ASSESSMENT
    ]
    return ComplianceEvidenceOut(
        id=evidence.id,
        project_id=evidence.project_id,
        unique_code=evidence.unique_code,
        title=evidence.title,
        description=evidence.description,
        issuing_organisation=evidence.issuing_organisation,
        issued_date=evidence.issued_date,
        expiry_date=evidence.expiry_date,
        provided_by=evidence.provided_by,
        provided_at=evidence.provided_at,
        notes=evidence.notes,
        validity_state=compute_evidence_validity_state(evidence),
        status=evidence.status,
        is_ended=evidence.status in dropped_states(ARTEFACT_TYPE_EVIDENCE),
        created_at=evidence.created_at,
        updated_at=evidence.updated_at,
        linked_requirement_ids=requirement_ids,
        linked_required_action_assessment_ids=action_ids,
    )


def list_expiring_or_expired_evidence(db: Session, *, project_id: uuid.UUID) -> list[ComplianceEvidence]:
    """Every live (not withdrawn) `ComplianceEvidence` row for `project_id` whose
    computed validity is `EXPIRING_SOON` or `EXPIRED` (§14) — backs both
    `GET .../expiring-evidence` and the `compliance_list_expiring_evidence`
    MCP tool. Withdrawn (no-longer-applicable) evidence is excluded: a row
    the project has already marked as no longer relevant isn't something
    worth surfacing as needing attention (see `ComplianceEvidenceValidityState`'s
    own docstring on why "applicable" and "valid" are different axes)."""
    all_evidence = db.scalars(
        select(ComplianceEvidence)
        .where(ComplianceEvidence.project_id == project_id, live_flat(ARTEFACT_TYPE_EVIDENCE, ComplianceEvidence.status))
        .order_by(ComplianceEvidence.unique_code, ComplianceEvidence.id)
    ).all()
    return [
        evidence
        for evidence in all_evidence
        if compute_evidence_validity_state(evidence)
        in (ComplianceEvidenceValidityState.EXPIRING_SOON, ComplianceEvidenceValidityState.EXPIRED)
    ]


def resolve_evidence_file_project_id(db: Session, file_id: uuid.UUID) -> uuid.UUID | None:
    """Resolves a `FileAsset` id to the project it belongs to, if it is
    attached to a piece of Compliance evidence (`ComplianceEvidenceFile`)
    — the Compliance module's own `ModuleDefinition.resolve_file_owner_
    project_id` hook (`app.modules.registry`), called generically by
    `routers.files.download_file` alongside every other owner-type check,
    without that core router needing to import anything from this module
    directly (the whole point of the hook: a core file that must stay
    module-agnostic can still authorize a module-owned attachment).

    Returns:
        The owning project's id, or `None` if `file_id` isn't a Compliance
        evidence attachment at all.
    """
    link = db.scalar(select(ComplianceEvidenceFile).where(ComplianceEvidenceFile.file_id == file_id))
    if link is None:
        return None
    evidence = db.get(ComplianceEvidence, link.evidence_id)
    return evidence.project_id if evidence is not None else None


# --- Scheduled reviews ---------------------------------------------------

#: Days before `ComplianceReview.next_due_date` that a `SCHEDULED` review is reported `DUE` rather than `UPCOMING`
#: (§17, §28). Shorter than `EVIDENCE_EXPIRY_WARNING_DAYS`: a review is an activity that needs time scheduled.
COMPLIANCE_REVIEW_DUE_WARNING_DAYS = 14


def compute_review_schedule_state(
    review: ComplianceReview, *, today: date | None = None
) -> Literal["upcoming", "due", "overdue"] | None:
    """Derives a `ComplianceReview`'s current schedule state (§17/§28) from
    `next_due_date` — never stored, mirroring `compute_evidence_validity_
    state`'s own "can't drift" reasoning.

    Rule:
    - Not `SCHEDULED` (i.e. `COMPLETED`) -> `None` (the concept doesn't
      apply to a completed review).
    - `next_due_date` already passed -> `OVERDUE`.
    - `next_due_date` within `COMPLIANCE_REVIEW_DUE_WARNING_DAYS` of today
      (inclusive) -> `DUE`.
    - Otherwise -> `UPCOMING`.

    Args:
        review: The row to evaluate.
        today: Overridable for tests; defaults to the real current date.

    Returns:
        The computed state, or `None` for a non-`SCHEDULED` review.
    """
    if review.status != ComplianceReviewStatus.SCHEDULED:
        return None
    today = today or date.today()
    if review.next_due_date < today:
        return "overdue"
    if review.next_due_date <= today + timedelta(days=COMPLIANCE_REVIEW_DUE_WARNING_DAYS):
        return "due"
    return "upcoming"


def build_review_out(
    db: Session, review: ComplianceReview, labels: PrincipalLabels | None = None
) -> ComplianceReviewOut:
    """Builds the response schema for one `ComplianceReview` row, filling in
    its computed `schedule_state`, current linked evidence ids, and its resolved standard/version identity — used by every endpoint
    (`router.py`/`project_router.py`) that returns one or more review rows,
    so these derived/joined fields are never built ad hoc per call site.

    A review is scoped either directly to a `ComplianceStandard`
    (`review.standard_id` set) or to one project's assignment of a specific
    version of a standard (`review.project_compliance_id` set) — see
    `ComplianceReview`'s own docstring. Either way, this resolves the same
    `standard_id`/`standard_reference`/`standard_name` so a review can be
    filtered/grouped by standard the same way regardless of which kind it
    is; `standard_version_id`/`version_label` stay `None` for a
    standard-level review since it isn't tied to one specific version.

    Args:
        labels: Pre-resolved owner labels (`principal_labels_for(db, reviews, "owner")`) when building
            many; resolved here when omitted.
    """
    labels = labels if labels is not None else principal_labels_for(db, [review], "owner")
    linked_evidence_ids = list(
        db.scalars(
            select(ComplianceReviewEvidenceLink.evidence_id)
            .where(ComplianceReviewEvidenceLink.review_id == review.id)
            .order_by(ComplianceReviewEvidenceLink.created_at, ComplianceReviewEvidenceLink.id)
        ).all()
    )
    standard: ComplianceStandard | None = None
    version: ComplianceStandardVersion | None = None
    if review.project_compliance_id is not None:
        project_compliance = db.get(ProjectCompliance, review.project_compliance_id)
        if project_compliance is not None:
            version = db.get(ComplianceStandardVersion, project_compliance.standard_version_id)
            if version is not None:
                standard = db.get(ComplianceStandard, version.standard_id)
    elif review.standard_id is not None:
        standard = db.get(ComplianceStandard, review.standard_id)
    return ComplianceReviewOut(
        id=review.id,
        standard_id=standard.id if standard is not None else None,
        standard_version_id=version.id if version is not None else None,
        standard_reference=standard.reference if standard is not None else None,
        standard_name=standard.name if standard is not None else None,
        version_label=version.version_label if version is not None else None,
        project_compliance_id=review.project_compliance_id,
        frequency_label=review.frequency_label,
        recurrence_days=review.recurrence_days,
        next_due_date=review.next_due_date,
        owner=principal_of(labels, review, "owner"),
        status=review.status,
        schedule_state=compute_review_schedule_state(review),
        notes=review.notes,
        outcome=review.outcome,
        completed_at=review.completed_at,
        completed_by=review.completed_by,
        created_by=review.created_by,
        created_at=review.created_at,
        updated_at=review.updated_at,
        linked_evidence_ids=linked_evidence_ids,
    )


def complete_review(
    db: Session, review: ComplianceReview, *, outcome: ComplianceReviewOutcome, notes: str, actor_id: uuid.UUID
) -> ComplianceReview | None:
    """Completes a `SCHEDULED` `ComplianceReview` (§17's "Review outcome").
    Caller (`router.py`/`project_router.py`) has already checked `review.
    status == SCHEDULED` (409 otherwise) — this function only performs the
    transition.

    Marks `review` itself `COMPLETED` (retained as history — §17 — never
    deleted or reopened) and, when `review.recurrence_days` is set, creates
    and returns a **new** `SCHEDULED` row for the next cycle (`next_due_date
    = today + recurrence_days`, same owner/standard-or-project-compliance/
    frequency_label/recurrence_days) — see `models.py`'s review design decisions
    for why a new row rather than reopening this one. A one-off review
    (`recurrence_days is None`) simply stays `COMPLETED` with nothing
    scheduled after it.

    Does not commit — caller commits as part of its own single transaction.

    Args:
        db: An active session (the new row, if any, is added but not
            flushed/committed).
        review: The row being completed. Mutated in place.
        outcome: The `ComplianceReviewOutcome` to record.
        notes: Replaces `review.notes` (mirrors `ProjectComplianceAssessmentUpdate.
            notes`'s own "supply the current full value" convention).
        actor_id: The user completing the review.

    Returns:
        The newly-created next-cycle `ComplianceReview`, or `None` if this
        review doesn't recur.
    """
    now = datetime.now(UTC)
    review.status = ComplianceReviewStatus.COMPLETED
    review.outcome = outcome
    review.notes = notes
    review.completed_at = now
    review.completed_by = actor_id

    if review.recurrence_days is None:
        return None

    next_review = ComplianceReview(
        standard_id=review.standard_id,
        project_compliance_id=review.project_compliance_id,
        frequency_label=review.frequency_label,
        recurrence_days=review.recurrence_days,
        next_due_date=effective_today() + timedelta(days=review.recurrence_days),
        owner_type=review.owner_type,
        owner_id=review.owner_id,
        created_by=actor_id,
    )
    db.add(next_review)
    return next_review


def get_effective_compliance_officers(db: Session, project_id: uuid.UUID) -> set[uuid.UUID]:
    """Users who should be notified as a project's compliance officers
    (§18): this project's effective project managers (who hold every
    Compliance Officer capability through `require_module_role`'s own
    composition) and everyone holding the `compliance_officer` role on this
    project, directly or through a group. Not an authorization check."""
    from app.services.rbac import get_effective_project_managers, module_role_holder_ids

    return get_effective_project_managers(db, project_id) | module_role_holder_ids(
        db, project_id, "compliance", "compliance_officer"
    )


def get_effective_compliance_managers(db: Session, organization_id: uuid.UUID) -> set[uuid.UUID]:
    """Users who should be notified as an organisation's compliance
    managers (§18) — direct `OrgRole.ORG_ADMIN` grants union anyone holding
    a direct `compliance_manager` `UserModuleRole` grant on this
    organisation. Direct-grant-only for `ORG_ADMIN` (unlike `get_effective_
    compliance_officers`'s reuse of the fuller `get_effective_project_
    managers`) — this codebase's org groups don't grant `OrgRole` members
    the way project groups grant `ProjectRole` members (no `OrgGroupRole`
    table exists), so there is no inheritance path to also cover. Not an
    authorization check — see this module's own docstring."""
    from app.models.enums import OrgRole
    from app.models.module_role import UserModuleRole
    from app.models.organization import UserOrgRole

    ids = set(
        db.scalars(
            select(UserOrgRole.user_id).where(
                UserOrgRole.organization_id == organization_id, UserOrgRole.role == OrgRole.ORG_ADMIN
            )
        ).all()
    )
    ids.update(
        db.scalars(
            select(UserModuleRole.user_id).where(
                UserModuleRole.organization_id == organization_id,
                UserModuleRole.module_key == "compliance",
                UserModuleRole.role_key == "compliance_manager",
                UserModuleRole.project_id.is_(None),
            )
        ).all()
    )
    return ids


# --- standard-scoped RBAC (standards_manager/standards_contributor) ----


def resolve_standard_organization_id(db: Session, standard_id: uuid.UUID) -> uuid.UUID | None:
    """This module's `ModuleRoleDefinition.resolve_entity_organization_id`
    hook for the `"standard"` scope — `app.services.rbac.
    require_module_role`'s generic module-owned-entity-scope branch calls
    this to resolve a `standard_id` path parameter to its owning
    organisation, exactly the same role a project's own id already plays
    for `"project"`-scoped roles (`app.services.rbac._project_organization_id`)."""
    standard = db.get(ComplianceStandard, standard_id)
    return standard.organization_id if standard is not None else None


def list_standards_for_entity_scope(db: Session, organization_id: uuid.UUID) -> list[tuple[uuid.UUID, str]]:
    """This module's `EntityScopeDefinition.list_entities` hook for the
    `"standard"` scope — every current standard in `organization_id`, as `(id, name)` pairs, for
    the Role Management UI's entity picker to render generically."""
    rows = db.execute(
        select(ComplianceStandard.id, ComplianceStandard.name)
        .where(ComplianceStandard.organization_id == organization_id)
        .order_by(ComplianceStandard.name)
    ).all()
    return [(row.id, row.name) for row in rows]


def _effective_org_group_member_ids(db: Session, org_group_id: uuid.UUID) -> set[uuid.UUID]:
    """Every user who is a direct or transitively-nested member of
    `org_group_id`.

    A thin wrapper over the shared implementation in core
    (`services.rbac.effective_org_group_member_ids`, also used by
    `_has_module_role_grant`'s group-grant branch), not a second copy of the
    same BFS."""
    from app.services import rbac

    return rbac.effective_org_group_member_ids(db, org_group_id)


def standard_manager_floor_covered_by_group_grants(
    db: Session, standard_id: uuid.UUID, *, exclude_org_group_id: uuid.UUID | None = None
) -> bool:
    """Whether this standard's manager floor is currently covered by at
    least one `GroupModuleRole` `standards_manager` grant whose granted
    group has at least one effective (possibly transitive) member — the group-grant sibling of `standard_manager_floor_
    covered_by_fallback`'s org-wide fallback-group check, checked
    alongside it wherever a `standards_manager` grant is about to be
    revoked (`router.py::revoke_standard_member_role`/`revoke_standard_
    group_role`).

    `exclude_org_group_id` lets `revoke_standard_group_role` ask "if I
    remove *this* group's own grant, is the floor still covered by some
    *other* group grant" without that grant's own about-to-be-revoked row
    counting towards its own answer."""
    from app.models.module_role import GroupModuleRole

    query = select(GroupModuleRole.org_group_id).where(
        GroupModuleRole.module_key == "compliance",
        GroupModuleRole.role_key == "standards_manager",
        GroupModuleRole.scope_entity_id == standard_id,
    )
    if exclude_org_group_id is not None:
        query = query.where(GroupModuleRole.org_group_id != exclude_org_group_id)
    group_ids = db.scalars(query).all()
    return any(len(_effective_org_group_member_ids(db, group_id)) > 0 for group_id in group_ids)


def get_default_standards_manager_group_id(db: Session, organization_id: uuid.UUID) -> uuid.UUID | None:
    """This organisation's designated fallback compliance-managers group
    (`ComplianceOrgSettings.default_standards_manager_group_id`),
    or `None` if never configured."""
    from app.modules.compliance.models import ComplianceOrgSettings

    settings = db.scalar(
        select(ComplianceOrgSettings).where(ComplianceOrgSettings.organization_id == organization_id)
    )
    return settings.default_standards_manager_group_id if settings is not None else None


def fallback_standards_manager_ids(db: Session, organization_id: uuid.UUID) -> set[uuid.UUID]:
    """Current members of this organisation's designated fallback
    compliance-managers group — empty if none is configured, or
    if the configured group currently has no members."""
    group_id = get_default_standards_manager_group_id(db, organization_id)
    if group_id is None:
        return set()
    return _effective_org_group_member_ids(db, group_id)


def standard_has_direct_manager_grant(db: Session, standard_id: uuid.UUID) -> bool:
    """Whether `standard_id` has at least one direct `standards_manager`
    `UserModuleRole` grant of its own — the primary way a
    standard's manager floor is satisfied; see `standard_manager_floor_
    covered_by_fallback` for the secondary, group-based way."""
    from app.models.module_role import UserModuleRole

    return (
        db.scalar(
            select(UserModuleRole.id).where(
                UserModuleRole.module_key == "compliance",
                UserModuleRole.role_key == "standards_manager",
                UserModuleRole.scope_entity_id == standard_id,
            )
        )
        is not None
    )


def standard_manager_floor_covered_by_fallback(db: Session, organization_id: uuid.UUID) -> bool:
    """Whether this organisation's designated fallback compliance-managers
    group currently has at least one member — if so, removing a
    standard's last remaining explicit `standards_manager` grant is safe,
    since the floor ("a standard must always have at least one
    standards_manager") is still genuinely satisfied by a real,
    resolvable set of people rather than merely a theoretical `OrgRole.
    ORG_ADMIN`/`compliance_manager` override."""
    return len(fallback_standards_manager_ids(db, organization_id)) > 0


def validate_fallback_group_member_removal(
    db: Session, org_group_id: uuid.UUID, member_user_id: uuid.UUID
) -> str | None:
    """This module's `ModuleDefinition.validate_org_group_member_removal`
    hook body — mirrors the project/org "last manager" floor's
    own "can't leave zero" shape one level up: if `org_group_id` is some
    organisation's designated fallback compliance-managers group,
    `member_user_id` is currently its *only* member, and at least one
    standard in that organisation has no explicit `standards_manager`
    grant of its own (i.e. is currently relying entirely on this group to
    satisfy its manager floor), removing that last member is blocked.

    Returns a human-readable block message, or `None` to allow the
    removal — `app.routers.orgs.remove_org_group_member` 400s with
    whatever this returns."""
    from app.modules.compliance.models import ComplianceOrgSettings

    settings = db.scalar(
        select(ComplianceOrgSettings).where(
            ComplianceOrgSettings.default_standards_manager_group_id == org_group_id
        )
    )
    if settings is None:
        return None
    current_members = _effective_org_group_member_ids(db, org_group_id)
    if current_members != {member_user_id}:
        return None

    standard_ids = db.scalars(  # query-order-ok: a failing standard gives the same message whichever comes first
        select(ComplianceStandard.id).where(
            ComplianceStandard.organization_id == settings.organization_id,
            ComplianceStandard.is_withdrawn.is_(False),
        )
    ).all()
    for standard_id in standard_ids:
        if not standard_has_direct_manager_grant(db, standard_id):
            return (
                "This group is this organisation's designated fallback compliance-managers group, and at "
                "least one compliance standard has no other explicit Standards Manager. Assign a direct "
                "Standards Manager to that standard, or designate a different fallback group, before "
                "removing this group's last member."
            )
    return None


def validate_fallback_group_deletion(db: Session, org_group_id: uuid.UUID) -> str | None:
    """This module's `validate_org_group_deletion` hook body: blocks deleting the organisation's fallback
    compliance-managers group while any active standard has no explicit `standards_manager`, because the setting's
    foreign key is `ON DELETE SET NULL` and deletion would leave those standards with no manager floor. The whole-group
    counterpart of `validate_fallback_group_member_removal`.

    Args:
        db: Database session (read-only use).
        org_group_id: The group about to be deleted.

    Returns:
        A human-readable block message, or `None` to allow the delete.
    """
    from app.modules.compliance.models import ComplianceOrgSettings

    settings = db.scalar(
        select(ComplianceOrgSettings).where(ComplianceOrgSettings.default_standards_manager_group_id == org_group_id)
    )
    if settings is None:
        return None
    standard_ids = db.scalars(  # query-order-ok: a failing standard gives the same message whichever comes first
        select(ComplianceStandard.id).where(
            ComplianceStandard.organization_id == settings.organization_id,
            ComplianceStandard.is_withdrawn.is_(False),
        )
    ).all()
    if any(not standard_has_direct_manager_grant(db, standard_id) for standard_id in standard_ids):
        return (
            "This group is this organisation's designated fallback compliance-managers group, and at least one "
            "compliance standard has no other explicit Standards Manager. Assign a direct Standards Manager to "
            "that standard, or designate a different fallback group, before deleting this group."
        )
    return None


def get_effective_standard_managers(db: Session, standard_id: uuid.UUID, organization_id: uuid.UUID) -> set[uuid.UUID]:
    """Users who currently satisfy this standard's `standards_manager`
    floor — direct `standards_manager` grants on this standard,
    union the fallback group's current members when this standard has no
    direct grant of its own (the fallback covers *every standard with no
    explicit grant*, not every standard unconditionally — a standard with
    its own explicit manager(s) is governed by exactly those people, not
    silently also by the whole fallback group). Does **not** include the
    org-wide `compliance_manager`/`OrgRole.ORG_ADMIN` override tier — own reasoning for why the
    floor is deliberately about a *dedicated, per-standard working group*,
    not merely "someone with access, one way or another." Not an
    authorization check — see this module's own docstring's "not an
    authorization check" convention for `get_effective_compliance_*`."""
    from app.models.module_role import UserModuleRole

    direct = set(
        db.scalars(
            select(UserModuleRole.user_id).where(
                UserModuleRole.module_key == "compliance",
                UserModuleRole.role_key == "standards_manager",
                UserModuleRole.scope_entity_id == standard_id,
            )
        ).all()
    )
    if direct:
        return direct
    return fallback_standards_manager_ids(db, organization_id)


# --- Cross-standard mapping + version impact -----------------------------


def _changed_content_fields(old: ComplianceRequirement, new: ComplianceRequirement) -> list[str]:
    """The subset of `reference`/`name`/`description`/`reasoning` that
    differ between two lineage-matched requirement rows — `diff_standard_
    versions`'s own content-equality rule for `modified` (a non-empty
    result) vs. unchanged (empty). Deliberately excludes `sort_order`/
    `parent_requirement_id`: §27's five categories are about a
    requirement's own content, not its position within the tree, and a
    requirement can legitimately move within a re-organised version
    without its own text having changed at all."""
    changed: list[str] = []
    if old.reference != new.reference:
        changed.append("reference")
    if old.name != new.name:
        changed.append("name")
    if old.description != new.description:
        changed.append("description")
    if old.reasoning != new.reasoning:
        changed.append("reasoning")
    return changed


def _find_replacement_mapping(
    new_requirement: ComplianceRequirement,
    *,
    old_version_id: uuid.UUID,
    already_matched_old_ids: set[uuid.UUID],
    mappings_by_requirement_id: dict[uuid.UUID, list[ComplianceRequirementMapping]],
    all_requirements_by_id: dict[uuid.UUID, ComplianceRequirement],
    relationship_types_by_id: dict[uuid.UUID, ComplianceMappingRelationshipTypeDefinition],
) -> tuple[ComplianceRequirementMapping, ComplianceRequirement, ComplianceMappingRelationshipTypeDefinition] | tuple[
    None, None, None
]:
    """Finds an explicit, non-archived `ComplianceRequirementMapping`
    linking `new_requirement` (which has no clone lineage into
    `old_version_id`) to a specific, not-yet-matched requirement that
    belongs to `old_version_id` — `diff_standard_versions`'s `replaced`
    category. A mapping to a requirement in some *other* standard (a
    genuine cross-standard link, not a same-standard replacement marker)
    never qualifies, since its `standard_version_id` can never equal
    `old_version_id`. Candidates are tried oldest-`created_at`-first for a
    deterministic result if more than one such mapping exists (see
    `diff_standard_versions`'s own docstring for why that ambiguity is a
    Compliance Manager's call, not this function's). Also returns the
    mapping's own relationship type — `diff_standard_versions`/`build_diff_out`
    surface its `implies_equivalence` flag on the `replaced` entry so a
    caller can tell, without a second lookup, whether this specific pair is
    even eligible to be offered for migration carry-forward (`models.py`'s
    cross-standard mapping design decisions)."""
    candidates = sorted(mappings_by_requirement_id.get(new_requirement.id, []), key=lambda m: m.created_at)
    for mapping in candidates:
        other_id = (
            mapping.to_requirement_id
            if mapping.from_requirement_id == new_requirement.id
            else mapping.from_requirement_id
        )
        other = all_requirements_by_id.get(other_id)
        if other is None or other.standard_version_id != old_version_id or other.id in already_matched_old_ids:
            continue
        return mapping, other, relationship_types_by_id[mapping.relationship_type_id]
    return None, None, None


class StandardVersionDiff:
    """Plain data holder for `diff_standard_versions`'s result — see that
    function's own docstring for what each field means. `modified`/
    `replaced`/`re_mapped` are lists of tuples rather than dataclasses,
    matching this file's existing "the router/schema layer shapes the
    response, this layer just returns the computed facts" convention
    (`ProjectComplianceStatusSummary`'s own plain-holder shape one section
    up)."""

    def __init__(
        self,
        *,
        old_version_id: uuid.UUID,
        new_version_id: uuid.UUID,
        added: list[ComplianceRequirement],
        removed: list[ComplianceRequirement],
        modified: list[tuple[ComplianceRequirement, ComplianceRequirement, list[str]]],
        replaced: list[
            tuple[
                ComplianceRequirement,
                ComplianceRequirement,
                ComplianceRequirementMapping,
                ComplianceMappingRelationshipTypeDefinition,
            ]
        ],
        re_mapped: list[tuple[ComplianceRequirement, ComplianceRequirement, list[uuid.UUID], list[uuid.UUID]]],
        unmodified_lineage_map: dict[uuid.UUID, uuid.UUID],
    ) -> None:
        self.old_version_id = old_version_id
        self.new_version_id = new_version_id
        self.added = added
        self.removed = removed
        self.modified = modified
        self.replaced = replaced
        self.re_mapped = re_mapped
        self.unmodified_lineage_map = unmodified_lineage_map


def diff_standard_versions(
    db: Session,
    *,
    standard_id: uuid.UUID,
    old_version: ComplianceStandardVersion,
    new_version: ComplianceStandardVersion,
) -> StandardVersionDiff:
    """§27's "what changed between standard versions": the diff between any two versions of the same standard, not
    necessarily adjacent. `router._clone_requirement_tree` clones from the immediately prior version, so tracing a v3
    requirement to v1 walks `ComplianceRequirement.cloned_from_requirement_id` hop by hop; every requirement of
    `standard_id` is loaded once for that walk.

    A new-version requirement's old-version ancestor is found by walking its `cloned_from_requirement_id` chain until a
    requirement of `old_version` is reached (a match) or the chain ends. Categories:
    - added: no ancestor and no explicit "replaces" mapping.
    - removed: an old-version requirement no new requirement's lineage or "replaces" mapping resolves to.
    - modified: has an ancestor, but `_changed_content_fields` finds a difference in `reference`, `name`, `description`
      or `reasoning`.
    - replaced: no ancestor, but a non-archived `ComplianceRequirementMapping` (either direction) links it to a not yet
      matched old-version requirement (`_find_replacement_mapping`; a same-standard, cross-version link reuses the
      mapping table). Each entry carries the relationship type's `implies_equivalence`
      (`ReplacedRequirementOut.implies_equivalence`), the first gate for carry-forward in `migrate_project_compliance`.
    - re_mapped: for every lineage-matched pair, the old requirement's non-archived mapping targets (either side) differ
      from the new one's; reported only when the old side had a mapping. Cloning never copies mappings, because a
      relationship asserted against one wording may not hold for the next, so this is how a Compliance Manager finds
      mappings to re-establish.
    - `unmodified_lineage_map` (`new_requirement_id -> old_requirement_id`): lineage-matched pairs with identical
      content, consumed by `migrate_project_compliance`; not part of `StandardVersionDiffOut`.

    Args:
        db: An active session.
        standard_id: The standard both versions belong to (verified by the caller).
        old_version: The earlier (lower `version_number`) version.
        new_version: The later (higher `version_number`) version.

    Returns:
        The computed `StandardVersionDiff`.
    """
    all_requirements = list(
        db.scalars(
            select(ComplianceRequirement)
            .join(
                ComplianceStandardVersion,
                ComplianceStandardVersion.id == ComplianceRequirement.standard_version_id,
            )
            .where(ComplianceStandardVersion.standard_id == standard_id)
            .order_by(ComplianceRequirement.sort_order, ComplianceRequirement.id)
        ).all()
    )
    all_requirements_by_id = {r.id: r for r in all_requirements}
    old_requirements = [r for r in all_requirements if r.standard_version_id == old_version.id]
    new_requirements = [r for r in all_requirements if r.standard_version_id == new_version.id]

    all_mappings = list(
        db.scalars(
            select(ComplianceRequirementMapping)
            .where(
                ComplianceRequirementMapping.is_withdrawn.is_(False),
                (ComplianceRequirementMapping.from_requirement_id.in_(all_requirements_by_id))
                | (ComplianceRequirementMapping.to_requirement_id.in_(all_requirements_by_id)),
            )
            .order_by(ComplianceRequirementMapping.created_at, ComplianceRequirementMapping.id)
        ).all()
    )
    targets_by_requirement_id: dict[uuid.UUID, set[uuid.UUID]] = {}
    mappings_by_requirement_id: dict[uuid.UUID, list[ComplianceRequirementMapping]] = {}
    for mapping in all_mappings:
        targets_by_requirement_id.setdefault(mapping.from_requirement_id, set()).add(mapping.to_requirement_id)
        targets_by_requirement_id.setdefault(mapping.to_requirement_id, set()).add(mapping.from_requirement_id)
        mappings_by_requirement_id.setdefault(mapping.from_requirement_id, []).append(mapping)
        mappings_by_requirement_id.setdefault(mapping.to_requirement_id, []).append(mapping)

    relationship_type_ids = {mapping.relationship_type_id for mapping in all_mappings}
    relationship_types_by_id = {
        rt.id: rt
        for rt in (
            db.scalars(
                select(ComplianceMappingRelationshipTypeDefinition).where(
                    ComplianceMappingRelationshipTypeDefinition.id.in_(relationship_type_ids)
                )
            ).all()
            if relationship_type_ids
            else []
        )
    }

    def _resolve_old_ancestor(requirement: ComplianceRequirement) -> ComplianceRequirement | None:
        current = requirement
        visited: set[uuid.UUID] = set()
        while current.cloned_from_requirement_id is not None and current.id not in visited:
            visited.add(current.id)
            parent = all_requirements_by_id.get(current.cloned_from_requirement_id)
            if parent is None:
                return None
            if parent.standard_version_id == old_version.id:
                return parent
            current = parent
        return None

    matched_old_ids: set[uuid.UUID] = set()
    added: list[ComplianceRequirement] = []
    modified: list[tuple[ComplianceRequirement, ComplianceRequirement, list[str]]] = []
    replaced: list[
        tuple[
            ComplianceRequirement,
            ComplianceRequirement,
            ComplianceRequirementMapping,
            ComplianceMappingRelationshipTypeDefinition,
        ]
    ] = []
    unmodified_lineage_map: dict[uuid.UUID, uuid.UUID] = {}

    for new_req in new_requirements:
        old_ancestor = _resolve_old_ancestor(new_req)
        if old_ancestor is not None:
            matched_old_ids.add(old_ancestor.id)
            changed_fields = _changed_content_fields(old_ancestor, new_req)
            if changed_fields:
                modified.append((old_ancestor, new_req, changed_fields))
            else:
                unmodified_lineage_map[new_req.id] = old_ancestor.id
            continue

        replacement_mapping, replaced_old_req, replacement_type = _find_replacement_mapping(
            new_req,
            old_version_id=old_version.id,
            already_matched_old_ids=matched_old_ids,
            mappings_by_requirement_id=mappings_by_requirement_id,
            all_requirements_by_id=all_requirements_by_id,
            relationship_types_by_id=relationship_types_by_id,
        )
        if replacement_mapping is not None and replaced_old_req is not None and replacement_type is not None:
            matched_old_ids.add(replaced_old_req.id)
            replaced.append((replaced_old_req, new_req, replacement_mapping, replacement_type))
        else:
            added.append(new_req)

    removed = [r for r in old_requirements if r.id not in matched_old_ids]

    re_mapped: list[tuple[ComplianceRequirement, ComplianceRequirement, list[uuid.UUID], list[uuid.UUID]]] = []
    lineage_pairs = list(unmodified_lineage_map.items()) + [(new.id, old.id) for old, new, _fields in modified]
    for new_id, old_id in lineage_pairs:
        old_targets = targets_by_requirement_id.get(old_id, set())
        if not old_targets:
            continue
        new_targets = targets_by_requirement_id.get(new_id, set())
        if old_targets != new_targets:
            re_mapped.append(
                (
                    all_requirements_by_id[old_id],
                    all_requirements_by_id[new_id],
                    sorted(old_targets),
                    sorted(new_targets),
                )
            )

    return StandardVersionDiff(
        old_version_id=old_version.id,
        new_version_id=new_version.id,
        added=added,
        removed=removed,
        modified=modified,
        replaced=replaced,
        re_mapped=re_mapped,
        unmodified_lineage_map=unmodified_lineage_map,
    )


def build_diff_out(diff: StandardVersionDiff) -> StandardVersionDiffOut:
    """Builds `GET .../diff/...`'s response schema from a computed
    `StandardVersionDiff` — see that function's own docstring for what each
    category means."""
    return StandardVersionDiffOut(
        old_version_id=diff.old_version_id,
        new_version_id=diff.new_version_id,
        added=[
            AddedRequirementOut(requirement=ComplianceRequirementSummaryOut.model_validate(r)) for r in diff.added
        ],
        removed=[
            RemovedRequirementOut(requirement=ComplianceRequirementSummaryOut.model_validate(r))
            for r in diff.removed
        ],
        modified=[
            ModifiedRequirementOut(
                old_requirement=ComplianceRequirementSummaryOut.model_validate(old),
                new_requirement=ComplianceRequirementSummaryOut.model_validate(new),
                changed_fields=changed_fields,
            )
            for old, new, changed_fields in diff.modified
        ],
        replaced=[
            ReplacedRequirementOut(
                old_requirement=ComplianceRequirementSummaryOut.model_validate(old),
                new_requirement=ComplianceRequirementSummaryOut.model_validate(new),
                mapping_id=mapping.id,
                relationship_type_id=mapping.relationship_type_id,
                implies_equivalence=relationship_type.implies_equivalence,
            )
            for old, new, mapping, relationship_type in diff.replaced
        ],
        re_mapped=[
            RemappedRequirementOut(
                old_requirement=ComplianceRequirementSummaryOut.model_validate(old),
                new_requirement=ComplianceRequirementSummaryOut.model_validate(new),
                old_mapping_target_requirement_ids=old_targets,
                new_mapping_target_requirement_ids=new_targets,
            )
            for old, new, old_targets, new_targets in diff.re_mapped
        ],
    )


class ProjectComplianceMigrationImpact:
    """Plain data holder — one new requirement's outcome of
    `migrate_project_compliance`, turned into `schemas.
    ProjectComplianceMigrationRequirementImpact` by `build_migration_
    result_out` below (this layer holds the ORM rows; the schema layer
    holds the flattened ids/strings a caller actually wants)."""

    def __init__(
        self,
        *,
        new_pcr: ProjectComplianceRequirement,
        requirement: ComplianceRequirement,
        change: Literal["unchanged", "modified", "added", "replaced"],
        carried_forward: bool,
        requires_reassessment: bool,
    ) -> None:
        self.new_pcr = new_pcr
        self.requirement = requirement
        self.change = change
        self.carried_forward = carried_forward
        self.requires_reassessment = requires_reassessment


class ProjectComplianceMigrationOutcome:
    """Plain data holder for `migrate_project_compliance`'s result. `
    invalidated` is exactly the subset of `impacts` whose `approval_state`
    was downgraded by `invalidate_approval_if_in_flight` during migration
    — the router logs/notifies each of these individually, mirroring
    `_invalidate_approvals_supported_by_evidence`'s own established
    "service returns what changed, router logs/notifies" split in
    `project_router.py`."""

    def __init__(
        self,
        *,
        new_project_compliance: ProjectCompliance,
        impacts: list[ProjectComplianceMigrationImpact],
        invalidated: list[tuple[ProjectComplianceRequirement, ComplianceApprovalState]],
    ) -> None:
        self.new_project_compliance = new_project_compliance
        self.impacts = impacts
        self.invalidated = invalidated


def migrate_project_compliance(
    db: Session,
    *,
    old_project_compliance: ProjectCompliance,
    new_version: ComplianceStandardVersion,
    actor_id: uuid.UUID,
    confirmed_replacement_requirement_ids: frozenset[uuid.UUID] = frozenset(),
) -> ProjectComplianceMigrationOutcome:
    """§27's user-triggered version migration. Creates a new `ProjectCompliance` rather than mutating the old one, because
    existing assignments must stay associated with their original version. It does not archive the old assignment and
    does not log or notify: the caller (`project_router.migrate_project_compliance_version`) does, as for
    `complete_review`.

    The new assignment's rows are materialised as for a new assignment (`materialize_assessment_rows`), then
    `diff_standard_versions`'s `unmodified_lineage_map` decides per new requirement whether the old assignment's
    assessment is carried forward:
    - Carried forward (content-identical lineage match to a requirement the old assignment has a row for):
      `explicit_applicability`, `justification`, `notes`, `compliance_status`, `assessed_at`, `assessed_by`,
      `applicability_set_at`, `applicability_set_by` and `approval_state` are copied, keeping the real provenance of the
      assessment. `approval_decided_at`, `approval_decided_by` and `decision_note` are not copied: they describe a
      sign-off against the old row, and the new row needs a fresh decision. `invalidate_approval_if_in_flight` is then
      applied to the copied state, so `PENDING_APPROVAL` and `APPROVED` become `NEEDS_ASSESSMENT` (§27); other
      states stay as copied.
    - Left at materialised defaults: every `added` or `modified` requirement and every `replaced` one except the case
      below, because nobody has assessed them against the new wording.
    - `replaced`, confirmed: copied exactly like an unchanged match, but only when both (1) the mapping's relationship
      type has `implies_equivalence=True` and (2) the new requirement's id is in `confirmed_replacement_requirement_ids`
      (a per-migration decision). Its `requires_reassessment` is always `True`, because the wording changed. A pair
      failing either gate is treated as `added`, so migration never silently changes historical assessments (§27).

    Does not commit; the caller commits in its own transaction.

    Args:
        db: An active session.
        old_project_compliance: The assignment migrated from; not mutated (archiving it is the caller's job).
        new_version: The `PUBLISHED`, higher-numbered version of the same standard migrated to (verified by the caller).
        actor_id: The user performing the migration (`assigned_by` on the new row).
        confirmed_replacement_requirement_ids: New-version requirement ids the caller validated as `replaced` and linked
            by an `implies_equivalence` mapping. Eligibility is re-derived from the fresh diff, so an id that fails
            either gate is ignored.

    Returns:
        The `ProjectComplianceMigrationOutcome`.
    """
    old_version = get_or_404(db, ComplianceStandardVersion, old_project_compliance.standard_version_id, "Compliance standard version")

    new_project_compliance = ProjectCompliance(
        project_id=old_project_compliance.project_id,
        standard_version_id=new_version.id,
        assigned_at=datetime.now(UTC),
        assigned_by=actor_id,
        target_compliance_date=old_project_compliance.target_compliance_date,
    )
    db.add(new_project_compliance)
    db.flush()
    materialize_assessment_rows(
        db, project_compliance_id=new_project_compliance.id, standard_version_id=new_version.id
    )

    diff = diff_standard_versions(
        db, standard_id=new_version.standard_id, old_version=old_version, new_version=new_version
    )
    modified_new_ids = {new.id for _old, new, _fields in diff.modified}
    replaced_by_new_id = {new.id: (old, relationship_type) for old, new, _mapping, relationship_type in diff.replaced}

    new_requirements_by_id = {
        r.id: r
        for r in db.scalars(
            select(ComplianceRequirement).where(ComplianceRequirement.standard_version_id == new_version.id)
        ).all()
    }
    old_pcrs_by_requirement_id = {
        pcr.requirement_id: pcr
        for pcr in db.scalars(
            select(ProjectComplianceRequirement).where(
                ProjectComplianceRequirement.project_compliance_id == old_project_compliance.id
            )
        ).all()
    }
    new_pcrs = db.scalars(
        select(ProjectComplianceRequirement)
        .where(ProjectComplianceRequirement.project_compliance_id == new_project_compliance.id)
        .order_by(ProjectComplianceRequirement.created_at, ProjectComplianceRequirement.id)
    ).all()

    impacts: list[ProjectComplianceMigrationImpact] = []
    invalidated: list[tuple[ProjectComplianceRequirement, ComplianceApprovalState]] = []

    for new_pcr in new_pcrs:
        requirement = new_requirements_by_id[new_pcr.requirement_id]
        old_requirement_id = diff.unmodified_lineage_map.get(new_pcr.requirement_id)
        old_pcr = old_pcrs_by_requirement_id.get(old_requirement_id) if old_requirement_id is not None else None
        replacement = replaced_by_new_id.get(new_pcr.requirement_id)

        if old_pcr is not None:
            new_pcr.explicit_applicability = old_pcr.explicit_applicability
            new_pcr.justification = old_pcr.justification
            new_pcr.notes = old_pcr.notes
            new_pcr.compliance_status = old_pcr.compliance_status
            new_pcr.assessed_at = old_pcr.assessed_at
            new_pcr.assessed_by = old_pcr.assessed_by
            new_pcr.applicability_set_at = old_pcr.applicability_set_at
            new_pcr.applicability_set_by = old_pcr.applicability_set_by
            new_pcr.approval_state = _carried_approval_state(old_pcr.approval_state)
            previous_approval_state = invalidate_approval_if_in_flight(new_pcr)
            if previous_approval_state is not None:
                invalidated.append((new_pcr, previous_approval_state))
            impacts.append(
                ProjectComplianceMigrationImpact(
                    new_pcr=new_pcr,
                    requirement=requirement,
                    change="unchanged",
                    carried_forward=True,
                    requires_reassessment=previous_approval_state is not None,
                )
            )
        elif replacement is not None:
            old_requirement, relationship_type = replacement
            old_pcr_for_replacement = old_pcrs_by_requirement_id.get(old_requirement.id)
            confirmed_and_eligible = (
                relationship_type.implies_equivalence
                and new_pcr.requirement_id in confirmed_replacement_requirement_ids
                and old_pcr_for_replacement is not None
            )
            if confirmed_and_eligible and old_pcr_for_replacement is not None:  # the second test narrows the type
                new_pcr.explicit_applicability = old_pcr_for_replacement.explicit_applicability
                new_pcr.justification = old_pcr_for_replacement.justification
                new_pcr.notes = old_pcr_for_replacement.notes
                new_pcr.compliance_status = old_pcr_for_replacement.compliance_status
                new_pcr.assessed_at = old_pcr_for_replacement.assessed_at
                new_pcr.assessed_by = old_pcr_for_replacement.assessed_by
                new_pcr.applicability_set_at = old_pcr_for_replacement.applicability_set_at
                new_pcr.applicability_set_by = old_pcr_for_replacement.applicability_set_by
                new_pcr.approval_state = _carried_approval_state(old_pcr_for_replacement.approval_state)
                previous_approval_state = invalidate_approval_if_in_flight(new_pcr)
                if previous_approval_state is not None:
                    invalidated.append((new_pcr, previous_approval_state))
            impacts.append(
                ProjectComplianceMigrationImpact(
                    new_pcr=new_pcr,
                    requirement=requirement,
                    change="replaced",
                    carried_forward=confirmed_and_eligible,
                    # Always True for `replaced`, carried forward or not: the wording changed even when a person
                    # judged the change immaterial, so a reviewer is pointed at it.
                    requires_reassessment=True,
                )
            )
        else:
            change: Literal["modified", "added"] = (
                "modified" if new_pcr.requirement_id in modified_new_ids else "added"
            )
            impacts.append(
                ProjectComplianceMigrationImpact(
                    new_pcr=new_pcr,
                    requirement=requirement,
                    change=change,
                    carried_forward=False,
                    requires_reassessment=True,
                )
            )

    return ProjectComplianceMigrationOutcome(
        new_project_compliance=new_project_compliance, impacts=impacts, invalidated=invalidated
    )


def build_migration_result_out(
    outcome: ProjectComplianceMigrationOutcome,
    *,
    previous_project_compliance_id: uuid.UUID,
    previous_standard_version_id: uuid.UUID,
) -> ProjectComplianceMigrationResultOut:
    """Builds the version-migration action's response schema from a
    computed `ProjectComplianceMigrationOutcome` — see `migrate_project_
    compliance`'s own docstring for what each impact category means."""
    requirement_impacts = [
        ProjectComplianceMigrationRequirementImpact(
            project_compliance_requirement_id=impact.new_pcr.id,
            requirement_id=impact.requirement.id,
            requirement_reference=impact.requirement.reference,
            requirement_name=impact.requirement.name,
            change=impact.change,
            carried_forward=impact.carried_forward,
            requires_reassessment=impact.requires_reassessment,
        )
        for impact in outcome.impacts
    ]
    return ProjectComplianceMigrationResultOut(
        new_project_compliance=ProjectComplianceOut.model_validate(outcome.new_project_compliance),
        previous_project_compliance_id=previous_project_compliance_id,
        previous_standard_version_id=previous_standard_version_id,
        new_standard_version_id=outcome.new_project_compliance.standard_version_id,
        total_requirements=len(outcome.impacts),
        carried_forward_count=sum(1 for impact in outcome.impacts if impact.carried_forward),
        requires_reassessment_count=sum(1 for impact in outcome.impacts if impact.requires_reassessment),
        added_count=sum(1 for impact in outcome.impacts if impact.change == "added"),
        modified_count=sum(1 for impact in outcome.impacts if impact.change == "modified"),
        replaced_count=sum(1 for impact in outcome.impacts if impact.change == "replaced"),
        requirement_impacts=requirement_impacts,
    )


# --- cross-assignment listings shared between project and org scope -----
#
# Each function computes one project's slice of a cross-assignment listing, so the organisation-wide aggregation
# endpoints in `router` call the same per-project computation as `project_router`. `list_non_compliant_requirements_for_
# project` and `list_pending_approvals_for_project` back the project listings; `list_outstanding_required_actions_for_
# project` and `list_recent_compliance_activity` are organisation-wide.


class ComplianceVersionCache:
    """Per-request cache of the assignment data compliance listings read: active assignments per project, standard
    versions, their standards, requirement lists, required actions and assessment rows. Organisation-wide listings call
    `preload_organization` once (a handful of queries) and walk every project from memory; without a preload each
    accessor queries on first use. Read-only, within one request.

    Args:
        db: The request's session.
    """

    def __init__(self, db: Session) -> None:
        self._db = db
        self._versions: dict[uuid.UUID, ComplianceStandardVersion | None] = {}
        self._standards: dict[uuid.UUID, ComplianceStandard | None] = {}
        self._requirements: dict[uuid.UUID, list[ComplianceRequirement]] = {}
        self._required_actions: dict[uuid.UUID, dict[uuid.UUID, ComplianceRequiredAction]] = {}
        self._assignments: dict[uuid.UUID, list[ProjectCompliance]] | None = None
        self._pcrs: dict[uuid.UUID, list[ProjectComplianceRequirement]] = {}
        self._reviews_by_assignment: dict[uuid.UUID, list[ComplianceReview]] | None = None
        self._reviews_by_standard: dict[uuid.UUID, list[ComplianceReview]] = {}

    def preload_organization(self, organization_id: uuid.UUID) -> None:
        """Loads every active assignment in the organisation's projects and
        the versions, standards, requirements and assessment rows they need.

        Args:
            organization_id: The organisation.
        """
        db = self._db
        assignments = db.scalars(
            select(ProjectCompliance)
            .join(Project, Project.id == ProjectCompliance.project_id)
            .where(Project.organization_id == organization_id, ProjectCompliance.is_archived.is_(False))
            .order_by(ProjectCompliance.created_at, ProjectCompliance.id)
        ).all()
        self._assignments = {}
        for assignment in assignments:
            self._assignments.setdefault(assignment.project_id, []).append(assignment)
        version_ids = {a.standard_version_id for a in assignments}
        if not version_ids:
            return
        versions = db.scalars(  # query-order-ok: only fills dicts keyed by id
            select(ComplianceStandardVersion).where(ComplianceStandardVersion.id.in_(version_ids))
        ).all()
        self._versions.update({v.id: v for v in versions})
        standard_ids = {v.standard_id for v in versions}
        self._standards.update({
            st.id: st
            for st in db.scalars(  # query-order-ok: only fills a dict keyed by id
                select(ComplianceStandard).where(ComplianceStandard.id.in_(standard_ids))
            ).all()
        })
        for version_id in version_ids:
            self._requirements.setdefault(version_id, [])
        for requirement in db.scalars(
            select(ComplianceRequirement)
            .where(ComplianceRequirement.standard_version_id.in_(version_ids))
            .order_by(ComplianceRequirement.sort_order, ComplianceRequirement.id)
        ).all():
            self._requirements[requirement.standard_version_id].append(requirement)
        for assignment in assignments:
            self._pcrs.setdefault(assignment.id, [])
        for pcr in db.scalars(
            select(ProjectComplianceRequirement)
            .where(ProjectComplianceRequirement.project_compliance_id.in_([a.id for a in assignments]))
            .order_by(ProjectComplianceRequirement.created_at, ProjectComplianceRequirement.id)
        ).all():
            self._pcrs[pcr.project_compliance_id].append(pcr)
        self._reviews_by_assignment = {}
        for review in db.scalars(
            select(ComplianceReview)
            .where(
                ComplianceReview.status == ComplianceReviewStatus.SCHEDULED,
                or_(
                    ComplianceReview.project_compliance_id.in_([a.id for a in assignments]),
                    ComplianceReview.standard_id.in_(standard_ids),
                ),
            )
            .order_by(ComplianceReview.next_due_date, ComplianceReview.id)
        ).all():
            if review.project_compliance_id is not None:
                self._reviews_by_assignment.setdefault(review.project_compliance_id, []).append(review)
            if review.standard_id is not None:
                self._reviews_by_standard.setdefault(review.standard_id, []).append(review)

    def scheduled_reviews(
        self, project_compliance_ids: list[uuid.UUID], standard_ids: set[uuid.UUID],
    ) -> list[ComplianceReview]:
        """Scheduled reviews of these assignments, then of these standards
        (the same two sets `list_reviews_due_for_project` queries)."""
        if self._reviews_by_assignment is not None:
            return [r for pc_id in project_compliance_ids for r in self._reviews_by_assignment.get(pc_id, [])] + [
                r for st_id in standard_ids for r in self._reviews_by_standard.get(st_id, [])
            ]
        reviews: list[ComplianceReview] = []
        if project_compliance_ids:
            reviews.extend(self._db.scalars(
                select(ComplianceReview)
                .where(
                    ComplianceReview.project_compliance_id.in_(project_compliance_ids),
                    ComplianceReview.status == ComplianceReviewStatus.SCHEDULED,
                )
                .order_by(ComplianceReview.next_due_date, ComplianceReview.id)
            ).all())
        if standard_ids:
            reviews.extend(self._db.scalars(
                select(ComplianceReview)
                .where(
                    ComplianceReview.standard_id.in_(standard_ids),
                    ComplianceReview.status == ComplianceReviewStatus.SCHEDULED,
                )
                .order_by(ComplianceReview.next_due_date, ComplianceReview.id)
            ).all())
        return reviews

    def assignments(self, project_id: uuid.UUID) -> list[ProjectCompliance]:
        """The project's active (non-archived) standard assignments."""
        if self._assignments is not None:
            return self._assignments.get(project_id, [])
        return list(self._db.scalars(
            select(ProjectCompliance)
            .where(ProjectCompliance.project_id == project_id, ProjectCompliance.is_archived.is_(False))
            .order_by(ProjectCompliance.created_at, ProjectCompliance.id)
        ).all())

    def pcrs(self, project_compliance_id: uuid.UUID) -> list[ProjectComplianceRequirement] | None:
        """The assignment's requirement rows if preloaded, else None."""
        return self._pcrs.get(project_compliance_id)

    def version(self, version_id: uuid.UUID) -> ComplianceStandardVersion | None:
        """The standard version, or None."""
        if version_id not in self._versions:
            self._versions[version_id] = self._db.get(ComplianceStandardVersion, version_id)
        return self._versions[version_id]

    def standard(self, standard_id: uuid.UUID) -> ComplianceStandard | None:
        """The standard, or None."""
        if standard_id not in self._standards:
            self._standards[standard_id] = self._db.get(ComplianceStandard, standard_id)
        return self._standards[standard_id]

    def require_version(self, version_id: uuid.UUID) -> ComplianceStandardVersion:
        """The standard version an assignment points at (a foreign key, so present), else 404."""
        version = self.version(version_id)
        if version is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Compliance standard version not found.")
        return version

    def require_standard(self, standard_id: uuid.UUID) -> ComplianceStandard:
        """The standard a version belongs to (a foreign key, so present), else 404."""
        standard = self.standard(standard_id)
        if standard is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Compliance standard not found.")
        return standard

    def requirements(self, version_id: uuid.UUID) -> list[ComplianceRequirement]:
        """Every requirement in the version."""
        if version_id not in self._requirements:
            self._requirements[version_id] = list(self._db.scalars(
                select(ComplianceRequirement)
                .where(ComplianceRequirement.standard_version_id == version_id)
                .order_by(ComplianceRequirement.sort_order, ComplianceRequirement.id)
            ).all())
        return self._requirements[version_id]

    def required_actions_by_id(self, version_id: uuid.UUID) -> dict[uuid.UUID, ComplianceRequiredAction]:
        """Every required action on the version's requirements, by id."""
        if version_id not in self._required_actions:
            requirement_ids = [r.id for r in self.requirements(version_id)]
            self._required_actions[version_id] = {
                a.id: a for a in self._db.scalars(  # query-order-ok: only fills a dict keyed by id
                    select(ComplianceRequiredAction).where(ComplianceRequiredAction.requirement_id.in_(requirement_ids))
                ).all()
            } if requirement_ids else {}
        return self._required_actions[version_id]


def list_non_compliant_requirements_for_project(
    db: Session, *, project_id: uuid.UUID, cache: ComplianceVersionCache | None = None,
) -> list[NonCompliantRequirementOut]:
    """Every applicable, Non-Compliant requirement across one project's
    active standard assignments (§20/§21's "Non-Compliant requirements" as
    its own drillable list) — shared by `project_router.py::list_non_
    compliant_requirements` (the `compliance_list_non_compliant_
    requirements` MCP tool) and `router.py`'s org-wide
    aggregation."""
    cache = cache or ComplianceVersionCache(db)
    assignments = cache.assignments(project_id)
    results: list[NonCompliantRequirementOut] = []
    for project_compliance in assignments:
        version = cache.require_version(project_compliance.standard_version_id)
        standard = cache.require_standard(version.standard_id)
        requirements = cache.requirements(version.id)
        pcrs, applicability = load_pcrs_and_applicability(
            db, project_compliance_id=project_compliance.id, standard_version_id=version.id,
            requirements=requirements, pcrs=cache.pcrs(project_compliance.id),
        )
        requirements_by_id = {r.id: r for r in requirements}
        for pcr in pcrs:
            effective, _source = applicability[pcr.requirement_id]
            if effective != ComplianceApplicability.APPLICABLE or pcr.compliance_status != ComplianceStatus.NON_COMPLIANT:
                continue
            requirement = requirements_by_id[pcr.requirement_id]
            results.append(
                NonCompliantRequirementOut(
                    project_compliance_id=project_compliance.id,
                    standard_id=standard.id,
                    standard_version_id=version.id,
                    standard_reference=standard.reference,
                    standard_name=standard.name,
                    version_label=version.version_label,
                    project_compliance_requirement_id=pcr.id,
                    requirement_id=requirement.id,
                    requirement_reference=requirement.reference,
                    requirement_name=requirement.name,
                    justification=pcr.justification,
                    notes=pcr.notes,
                    assessed_at=pcr.assessed_at,
                    assessed_by=pcr.assessed_by,
                )
            )
    return results


def list_pending_approvals_for_project(
    db: Session, *, project_id: uuid.UUID, cache: ComplianceVersionCache | None = None,
) -> list[PendingApprovalOut]:
    """Every requirement currently `PENDING_APPROVAL` across one project's
    active standard assignments (§12's "Pending Approval" as its own
    drillable list) — shared by `project_router.py::list_pending_approvals`
    (the `compliance_list_pending_approvals` MCP tool) and `router.py`'s
    org-wide aggregation. Mirrors `list_non_compliant_requirements_
    for_project`'s exact loop shape above."""
    cache = cache or ComplianceVersionCache(db)
    assignments = cache.assignments(project_id)
    results: list[PendingApprovalOut] = []
    for project_compliance in assignments:
        version = cache.require_version(project_compliance.standard_version_id)
        standard = cache.require_standard(version.standard_id)
        requirements = cache.requirements(version.id)
        pcrs, _applicability = load_pcrs_and_applicability(
            db, project_compliance_id=project_compliance.id, standard_version_id=version.id,
            requirements=requirements, pcrs=cache.pcrs(project_compliance.id),
        )
        requirements_by_id = {r.id: r for r in requirements}
        for pcr in pcrs:
            if pcr.approval_state != ComplianceApprovalState.PENDING_APPROVAL:
                continue
            requirement = requirements_by_id[pcr.requirement_id]
            results.append(
                PendingApprovalOut(
                    project_compliance_id=project_compliance.id,
                    standard_id=standard.id,
                    standard_version_id=version.id,
                    standard_reference=standard.reference,
                    standard_name=standard.name,
                    version_label=version.version_label,
                    project_compliance_requirement_id=pcr.id,
                    requirement_id=requirement.id,
                    requirement_reference=requirement.reference,
                    requirement_name=requirement.name,
                    compliance_status=pcr.compliance_status,
                    assessed_at=pcr.assessed_at,
                    assessed_by=pcr.assessed_by,
                )
            )
    return results


def list_outstanding_required_actions_for_project(
    db: Session, *, project_id: uuid.UUID, cache: ComplianceVersionCache | None = None,
) -> list[OutstandingRequiredActionOut]:
    """Every incomplete `ComplianceRequiredActionAssessment` whose owning
    requirement is currently applicable, across one project's active
    standard assignments (§22's "outstanding Required Actions" as its own
    drillable list, alongside the per-requirement nested
    `.../required-action-assessments` endpoint). Shared by `project_router.py::list_outstanding_
    required_actions` and `router.py`'s org-wide aggregation.
    Mirrors `list_non_compliant_requirements_for_project`'s exact loop
    shape, one level deeper (per-PCR required-action assessments rather
    than the PCR itself)."""
    project = project_or_404(db, project_id)
    cache = cache or ComplianceVersionCache(db)
    assignments = cache.assignments(project_id)
    results: list[OutstandingRequiredActionOut] = []
    for project_compliance in assignments:
        version = cache.require_version(project_compliance.standard_version_id)
        standard = cache.require_standard(version.standard_id)
        requirements = cache.requirements(version.id)
        pcrs, applicability = load_pcrs_and_applicability(
            db, project_compliance_id=project_compliance.id, standard_version_id=version.id,
            requirements=requirements, pcrs=cache.pcrs(project_compliance.id),
        )
        requirements_by_id = {r.id: r for r in requirements}
        required_actions_by_id = cache.required_actions_by_id(version.id)
        # One query for the whole assignment's incomplete assessments, not
        # one per requirement row.
        assessments_by_pcr: dict[uuid.UUID, list[ComplianceRequiredActionAssessment]] = {}
        if pcrs:
            for assessment in db.scalars(
                select(ComplianceRequiredActionAssessment)
                .where(
                    ComplianceRequiredActionAssessment.project_compliance_requirement_id.in_([p.id for p in pcrs]),
                    ComplianceRequiredActionAssessment.is_completed.is_(False),
                )
                .order_by(ComplianceRequiredActionAssessment.created_at, ComplianceRequiredActionAssessment.id)
            ).all():
                assessments_by_pcr.setdefault(assessment.project_compliance_requirement_id, []).append(assessment)
        assignee_labels = principal_labels_for(db, [a for rows in assessments_by_pcr.values() for a in rows], "assignee")
        for pcr in pcrs:
            effective, _source = applicability[pcr.requirement_id]
            if effective != ComplianceApplicability.APPLICABLE:
                continue
            requirement = requirements_by_id[pcr.requirement_id]
            for assessment in assessments_by_pcr.get(pcr.id, []):
                required_action = required_actions_by_id[assessment.required_action_id]
                results.append(
                    OutstandingRequiredActionOut(
                        project_id=project_id,
                        project_name=project.name,
                        project_compliance_id=project_compliance.id,
                        standard_id=standard.id,
                        standard_version_id=version.id,
                        standard_reference=standard.reference,
                        standard_name=standard.name,
                        version_label=version.version_label,
                        project_compliance_requirement_id=pcr.id,
                        requirement_id=requirement.id,
                        requirement_reference=requirement.reference,
                        requirement_name=requirement.name,
                        required_action_assessment_id=assessment.id,
                        required_action_id=required_action.id,
                        required_action_name=required_action.name,
                        is_mandatory=required_action.is_mandatory,
                        assignee=principal_of(assignee_labels, assessment, "assignee"),
                        due_date=assessment.due_date,
                        notes=assessment.notes,
                    )
                )
    return results


def list_reviews_due_for_project(
    db: Session, *, project_id: uuid.UUID, include_upcoming: bool = False,
    cache: ComplianceVersionCache | None = None,
) -> list[ComplianceReview]:
    """Unified review listing (§17/§28) across every review relevant to one
    project: its own project-level reviews, plus every review of a standard
    the project is currently (non-archived-ly) assigned to — shared by
    `project_router.py::list_reviews_due` (the `compliance_list_reviews_
    due` MCP tool, always `include_upcoming=False`) and `router.py`'s
    org-wide aggregation (which passes `include_upcoming=True` for
    §23's "Upcoming compliance deadlines/reviews" widget, since that needs
    reviews not yet due as well as ones already due/overdue).

    Args:
        db: Active session.
        project_id: The project to gather reviews for.
        include_upcoming: When `False` (the default, matching this
            function's original behaviour), only `due`/`overdue`
            reviews are returned. When `True`, `upcoming` reviews are
            included too.
        cache: Shared by org-wide callers across projects; one is created
            when omitted.
    """
    cache = cache or ComplianceVersionCache(db)
    assignments = cache.assignments(project_id)
    project_compliance_ids = [a.id for a in assignments]
    standard_ids: set[uuid.UUID] = set()
    for assignment in assignments:
        version = cache.version(assignment.standard_version_id)
        if version is not None:
            standard_ids.add(version.standard_id)

    reviews = cache.scheduled_reviews(project_compliance_ids, standard_ids)
    wanted_states = ("upcoming", "due", "overdue") if include_upcoming else ("due", "overdue")
    return [review for review in reviews if compute_review_schedule_state(review) in wanted_states]


#: `AuditEvent.action` values against a `project_compliance_requirement` entity that `list_recent_compliance_activity`
#: surfaces (§23 "Recently changed compliance assessments"): an explicit allowlist, so a later unrelated audit action does
#: not appear in this widget without a decision.
_RECENT_ACTIVITY_ACTIONS = (
    "assessed",
    "applicability_changed",
    "submitted_for_approval",
    "approved",
    "rejected",
    "approval_invalidated",
)


def list_recent_compliance_activity(
    db: Session, *, organization_id: uuid.UUID, limit: int = 20
) -> list[ComplianceRecentActivityOut]:
    """The most recent `project_compliance_requirement` audit events across
    every project in the organisation (§23's "Recently changed compliance
    assessments"), resolved to a human-readable project/standard/
    requirement label. `AuditEvent` rows logged by `project_router.py`
    against a `ProjectComplianceRequirement` carry `project_id` but not
    `organization_id` (see `AuditEvent`'s own docstring — project-scoped
    mutations only ever set `project_id`), so this joins through `Project`
    to scope by organisation, the same join `router.py::list_all_project_
    compliance` already uses for its own org-wide query.

    A `ProjectComplianceRequirement` referenced by a stale audit event that
    can no longer be resolved (should not happen in practice — PCR rows are
    never deleted, only their owning assignment is archived) is silently
    skipped rather than raising, since this is a best-effort recency feed,
    not a source of truth.
    """
    events = db.scalars(
        select(AuditEvent)
        .join(Project, Project.id == AuditEvent.project_id)
        .where(
            Project.organization_id == organization_id,
            AuditEvent.entity_type == "project_compliance_requirement",
            AuditEvent.action.in_(_RECENT_ACTIVITY_ACTIONS),
        )
        .order_by(AuditEvent.created_at.desc())
        .limit(limit)
    ).all()

    results: list[ComplianceRecentActivityOut] = []
    for event in events:
        pcr = db.get(ProjectComplianceRequirement, uuid.UUID(event.entity_id))
        if pcr is None:
            continue
        project_compliance = db.get(ProjectCompliance, pcr.project_compliance_id)
        requirement = db.get(ComplianceRequirement, pcr.requirement_id)
        if project_compliance is None or requirement is None:
            continue
        version = db.get(ComplianceStandardVersion, project_compliance.standard_version_id)
        standard = db.get(ComplianceStandard, version.standard_id) if version is not None else None
        project = db.get(Project, event.project_id)
        if version is None or standard is None or project is None:
            continue
        results.append(
            ComplianceRecentActivityOut(
                id=event.id,
                project_id=project.id,
                project_name=project.name,
                standard_reference=standard.reference,
                standard_name=standard.name,
                version_label=version.version_label,
                requirement_reference=requirement.reference,
                requirement_name=requirement.name,
                action=event.action,
                actor_id=event.actor_id,
                created_at=event.created_at,
            )
        )
    return results
