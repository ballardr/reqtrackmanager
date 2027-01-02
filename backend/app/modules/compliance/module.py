"""
Module: modules.compliance.module

Registers the Compliance Module through `MODULE_DEFINITION` (appended to `app.modules.registry.INSTALLED_MODULES`).

Roles: `compliance_manager` (organisation) and `compliance_officer` (project) are module-contributed roles, separate
from `OrgRole` / `ProjectRole` (§3, §26). `standards_manager` and `standards_contributor` use the module-owned
`scope="standard"` through `ModuleRoleDefinition`'s entity-scope mechanism (`overridden_by`,
`resolve_entity_organization_id`), so core `app.services.rbac` has no per-module scope literal (see `docs/modules.md`,
"Module-contributed RBAC").

Routers (imported lazily to avoid import cycles with the registry):
- `get_router()`: `router`, mounted at `/api/v1/orgs/{organization_id}/modules/compliance`: standards, mapping and
  version impact, reviews, applicability defaults.
- `get_project_router()`: `project_router`, mounted at `/api/v1/projects/{project_id}/modules/compliance`: project
  assignment, assessment, evidence, approval, project reviews. MCP tools under this prefix take `project_id` only.
- `get_global_router()`: `global_router`, mounted at `/api/v1/compliance`: the cross-organisation navigation endpoints.

MCP surface: `mcp_tools` declares a tool for nearly every endpoint of `router.py` and `project_router.py`, gated by the
global `MCP_WRITES_ENABLED` switch and the caller's RBAC role, except:
1. `approve_requirement` / `reject_requirement` are declared but reachable through MCP only when the project's and its
   organisation's `allow_ai_approvals` are both enabled (`app.services.rbac.require_ai_approvals_enabled`).
2. `assign_standard_member_role`, `revoke_standard_member_role`, `assign_standard_group_role` and
   `revoke_standard_group_role` are not declared: they grant RBAC roles, not compliance data, and no RBAC role-grant
   endpoint is MCP-reachable.
3. `import_standard` and `upload_evidence_attachment` are not declared: both take `multipart/form-data`, and the module
   tool proxy sends only JSON bodies.
`complete_standard_review` is not declared either: recording a review outcome is MCP-excluded, as core's
`record_review_outcome` is (see `project_router.reviews.complete_project_review`).
`compliance_migrate_project_compliance_version` carries `confirmed_replacement_requirement_ids` (see `models.py`) as a
plain array-of-uuid body parameter.

Registry hooks and fields used:
- `resolve_file_owner_project_id`: resolves a `ComplianceEvidenceFile` to its project so `GET /api/v1/files/{id}` can
  authorise an evidence attachment without importing this module.
- `scheduled_jobs`: four APScheduler jobs, one per date-driven sweep in `scheduler.py`.
- `on_org_created` (`_seed_org_defaults`): seeds the organisation's default action types.
- `project_nav_visible` (`_project_nav_visible`): hides the nav entry until a standard is assignable
  (`service.has_assignable_standard`).
- `on_project_created` (`_reconcile_new_project`): reconciles a new project against every `applies_to_all_projects`
  standard (`service.reconcile_new_project_for_all_standards`).
- `entity_scopes`: registers the `"standard"` scope. `migrations_dir`: this module's Alembic revisions, in the one
  linear chain. `frontend_manifest`: a Tier A manifest whose `nav_path` carries the `"{project_id}"` placeholder
  (`/projects/:projectId/modules/compliance` in `frontend/src/modules/registry.ts`).

Fine-grained permissions: the four roles declare `permissions`. `create_evidence` and `update_evidence`
(`project_router/evidence.py`) and `update_requirement` (`router/version_requirements.py`, the entity-scoped `"standard"`
axis) accept `require_permission` as an alternative to their `require_module_role` gate; the other gates are unchanged.
See `service.py` for the permission atoms and why the entity-scoped ones reuse the `project_compliance_requirement` type.

External dependencies: `app.modules.registry` dataclasses; `router`, `project_router`, `global_router`, `service` and
`scheduler`, each imported lazily inside the hook that uses it to avoid import cycles.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import UUID

from fastapi import APIRouter
from sqlalchemy.orm import Session

from app.modules.compliance.approval import ASSESSMENT_APPROVAL_GATES
from app.modules.compliance.configuration import CONFIGURATION_SECTIONS
from app.modules.compliance.configuration_checks import CONFIGURATION_CHECKS
from app.modules.compliance.interface_declarations import INTERFACE_GAPS, NO_SCREEN
from app.modules.compliance.lifecycles import LIFECYCLES, NOT_ABANDONABLE
from app.modules.compliance.long_text import MARKDOWN_FIELDS, PLAIN_TEXT_FIELDS
from app.modules.compliance.mcp_families import MCP_KEPT_TYPED, MCP_PARTS, MCP_SETTINGS, MCP_VOCABULARIES
from app.modules.compliance.mcp_lookups import ID_SOURCES, LOOKUP_TOOLS
from app.modules.compliance.mcp_record_types import MCP_RECORD_TYPES, NO_MCP_RECORD_TYPE
from app.modules.compliance.models import (
    ARTEFACT_TYPE_EVIDENCE,
    EVIDENCE_CODE_PREFIX,
    ComplianceRequiredActionAssessment,
    ComplianceReview,
    ComplianceStandard,
)
from app.modules.compliance.perf_dataset import (
    generate_compliance_requirements,
    generate_evidence,
    generate_project_compliance,
    generate_required_action_assessments,
)
from app.modules.compliance.record_attachments import NO_RECORD_ATTACHMENTS, RECORD_ATTACHMENTS
from app.modules.compliance.record_tables import (
    NOT_COPYABLE,
    NOT_CREATABLE_FROM_LINKS,
    NOT_IMPORTABLE,
    NOT_PLACEABLE,
    RECORD_TABLES,
)
from app.modules.compliance.report_fields import REPORT_FIELDS
from app.modules.compliance.report_starters import REPORT_STARTER_SECTIONS
from app.modules.compliance.reports_definitions import REPORT_DEFINITIONS
from app.modules.compliance.review_adapter import COMPLIANCE_REVIEW_ADAPTER, REVIEW_ARTEFACT_TYPE
from app.modules.compliance.rights import RECORD_RIGHTS
from app.modules.compliance.scaling_probes import SCALING_PROBES
from app.modules.compliance.search import SEARCH_PROVIDERS, SEARCH_SCOPES
from app.modules.compliance.service import (
    COMPLIANCE_ACTION_ASSESSMENT_MANAGE_PERMISSION,
    COMPLIANCE_ACTION_ASSESSMENT_VIEW_PERMISSION,
    COMPLIANCE_CLAUSE_VIEW_PERMISSION,
    COMPLIANCE_EVIDENCE_MANAGE_PERMISSION,
    COMPLIANCE_EVIDENCE_PROPOSE_CREATE_PERMISSION,
    COMPLIANCE_EVIDENCE_VIEW_PERMISSION,
    COMPLIANCE_MODULE_KEY,
    COMPLIANCE_REQUIREMENT_APPROVE_BASELINE_PERMISSION,
    COMPLIANCE_REQUIREMENT_MANAGE_PERMISSION,
    COMPLIANCE_REQUIREMENT_PROPOSE_CREATE_PERMISSION,
    COMPLIANCE_REQUIREMENT_VIEW_PERMISSION,
    COMPLIANCE_STANDARD_CONTENT_APPROVE_BASELINE_PERMISSION,
    COMPLIANCE_STANDARD_CONTENT_MANAGE_PERMISSION,
)
from app.modules.compliance.summaries import ARTEFACT_SUMMARY_PROVIDERS, ARTEFACT_TYPE_LABELS
from app.modules.registry import (
    ArtefactChange,
    EntityScopeDefinition,
    McpToolDefinition,
    ModuleDefinition,
    ModuleFrontendManifest,
    ModuleOrgBundleHooks,
    ModuleProjectBundleHooks,
    ModuleRoleDefinition,
    ModuleScheduledJob,
    OverviewWidgetType,
    PerfDatasetGenerator,
    PrincipalReference,
    RecordRef,
    SeedHook,
    with_mcp_parts,
)
from app.modules.seams import PageRead
from app.services.report_framework import report_mcp_tools

if TYPE_CHECKING:
    from app.models.file import FileAsset
    from app.models.organization import Organization
    from app.models.project import Project
    from app.models.user import User
    from app.services.bundle_common import BundleImportWarnings, UserResolver


_ROUTER_PREFIX = f"/api/v1/orgs/{{organization_id}}/modules/{COMPLIANCE_MODULE_KEY}"
_PROJECT_ROUTER_PREFIX = f"/api/v1/projects/{{project_id}}/modules/{COMPLIANCE_MODULE_KEY}"

# The body of every tool that changes an item's place among its siblings.
_MOVE_PARAMS: tuple[dict, ...] = (
    {"name": "position", "type": "integer", "required": False, "in": "body",
     "description": "The 1-based place the item takes, 1 being the first; a repeated call leaves the same order. Send this or `direction`."},
    {"name": "direction", "type": "string", "required": False, "in": "body",
     "description": "`up` or `down`: one place earlier or later; each call moves again. Send this or `position`."},
)

# Mirrors `export.ORG_MERGE_RESOLUTION_CHOICES`; defined locally so `ModuleOrgBundleHooks` is built from a static literal
# with no import-cycle risk.
_ORG_MERGE_RESOLUTION_CHOICES = {"compliance_standard": frozenset({"skip", "import_as_copy"})}

# Mirrors the `models.ARTEFACT_TYPE_*` constants for the same reason. This module's contribution to the shared artefact
# type vocabulary: `ArtefactLink` rows with `source_type="compliance_evidence"` point at the two assessment types below,
# and `compliance_requirement` (a standard's clause, organisation-owned) is the target of a core requirement's
# traceability links.
_ARTEFACT_TYPES = (
    "compliance_requirement",
    "compliance_evidence",
    "project_compliance_requirement",
    "compliance_required_action_assessment",
)


# The people fields, which may name a user or a group (`services.principals`): a standard's owner is
# mandatory (so deleting its group must reassign), a review's owner and an assessment's assignee are
# optional. A standard-level review and a standard are organisation-scoped (no project group), a
# project review and an assessment may also name the project's groups.
_PRINCIPAL_REFERENCES = (
    PrincipalReference(
        model=ComplianceStandard, field="owner", label="compliance standard owners",
        audit_entity_type="compliance_standard", mandatory=True,
    ),
    PrincipalReference(
        model=ComplianceReview, field="owner", label="compliance review owners",
        audit_entity_type="compliance_review",
    ),
    PrincipalReference(
        model=ComplianceRequiredActionAssessment, field="assignee", label="required action assignees",
        audit_entity_type="compliance_required_action_assessment",
    ),
)


def _principal_param(field: str, what: str, *, required: bool = False, org_only: bool = False) -> dict:
    """Tool-parameter definition for a people field: `{"type": "user" | "org_group" | "project_group", "id": uuid}`."""
    kinds = '"user" | "org_group"' if org_only else '"user" | "org_group" | "project_group"'
    return {
        "name": field, "type": "object", "required": required, "in": "body",
        "description": f"Who {what}: {{\"type\": {kinds}, \"id\": uuid}}." + ("" if required else " Null clears it."),
    }


def get_router() -> APIRouter | None:
    """Returns this module's org-scoped `APIRouter` (standards
    management and standard-to-project assignment). Imported inside the function body, not at module
    top-level, to avoid any import-cycle risk with this module's own
    registration (see this module's own docstring)."""
    from app.modules.compliance.router import router as compliance_router

    return compliance_router


def get_project_router() -> APIRouter | None:
    """Returns this module's project-scoped `APIRouter` (project
    compliance assignment and assessment). Imported inside the function
    body for the same import-cycle reason as `get_router()`."""
    from app.modules.compliance.project_router import router as compliance_project_router

    return compliance_project_router


def get_global_router() -> APIRouter | None:
    """Returns this module's third router ("Compliance
    Standards" as a first-class, cross-org, project-like nav entity),
    mounted with no `organization_id`/`project_id` in its own path root at
    all (`nav-visibility`, `standards/{standard_id}`) — see `app.modules.
    registry.ModuleDefinition.get_global_router`'s own docstring for why
    neither `get_router()` nor `get_project_router()` fits these two
    endpoints. Imported inside the function body for the same import-cycle
    reason as `get_router()`/`get_project_router()`."""
    from app.modules.compliance.global_router import router as compliance_global_router

    return compliance_global_router


def resolve_file_owner_project_id(db: Session, file_id: UUID) -> UUID | None:
    """This module's `ModuleDefinition.resolve_file_owner_project_id` hook
 — imported lazily for the same import-cycle reason as
    `get_router()`/`get_project_router()`."""
    from app.modules.compliance.service import resolve_evidence_file_project_id

    return resolve_evidence_file_project_id(db, file_id)


def _artefact_dependents(db: Session, refs: set[RecordRef]) -> set[RecordRef]:
    """`ModuleDefinition.artefact_dependents`; imported lazily like `get_router`."""
    from app.modules.compliance.evidence_changes import artefact_dependents

    return artefact_dependents(db, refs)


def _on_artefact_changed(db: Session, change: ArtefactChange) -> None:
    """`ModuleDefinition.on_artefact_changed`: invalidates the approvals resting on a withdrawn piece of evidence; imported
    lazily like `get_router`."""
    from app.modules.compliance.evidence_changes import on_artefact_changed

    on_artefact_changed(db, change)


def _seed_org_defaults(db: Session, organization_id: UUID) -> None:
    """`ModuleDefinition.on_org_created` hook: seeds the organisation's default compliance action types. Imported lazily
    to avoid an import cycle."""
    from app.modules.compliance.service import seed_compliance_action_types

    seed_compliance_action_types(db, organization_id)


def _project_nav_visible(db: Session, project: Project) -> bool:
    """`ModuleDefinition.project_nav_visible` hook: hides the module's project nav entry until the organisation has an
    assignable standard. Imported lazily to avoid an import cycle."""
    from app.modules.compliance.service import has_assignable_standard

    return has_assignable_standard(db, project.organization_id)


def _resolve_standard_organization_id(db: Session, standard_id: UUID) -> UUID | None:
    """This module's `ModuleRoleDefinition.resolve_entity_organization_id`
    hook for the `"standard"` scope — imported lazily for the
    same import-cycle reason as `get_router()`."""
    from app.modules.compliance.service import resolve_standard_organization_id

    return resolve_standard_organization_id(db, standard_id)


def _list_standards_for_entity_scope(db: Session, organization_id: UUID) -> list[tuple[UUID, str]]:
    """This module's `EntityScopeDefinition.list_entities` hook for the
    `"standard"` scope — imported lazily for the same import-cycle reason as `get_router()`."""
    from app.modules.compliance.service import list_standards_for_entity_scope

    return list_standards_for_entity_scope(db, organization_id)


def _reconcile_new_project(db: Session, project: Project, actor_id: UUID) -> None:
    """This module's `ModuleDefinition.on_project_created` hook
    — reconciles a brand-new project against every `applies_to_all_
    projects` standard in its organisation, the same treatment a pre-
    existing project already got when the standard was switched into that
    mode. Imported lazily for the same import-cycle reason as
    `get_router()`."""
    from app.modules.compliance.service import reconcile_new_project_for_all_standards

    reconcile_new_project_for_all_standards(db, project=project, actor_id=actor_id)


def _validate_org_group_member_removal(db: Session, org_group_id: UUID, member_user_id: UUID) -> str | None:
    """This module's `ModuleDefinition.validate_org_group_member_removal`
    hook — blocks removing a user from this organisation's
    designated fallback compliance-managers group when they're its last
    remaining member and at least one standard in that organisation
    currently relies on the fallback for its own `standards_manager` floor
    (no explicit per-standard grant of its own). Imported lazily for the
    same import-cycle reason as `get_router()`."""
    from app.modules.compliance.service import validate_fallback_group_member_removal

    return validate_fallback_group_member_removal(db, org_group_id, member_user_id)


def _validate_org_group_deletion(db: Session, org_group_id: UUID) -> str | None:
    """This module's `ModuleDefinition.validate_org_group_deletion` hook —
    blocks deleting the organisation's fallback compliance-managers group
    while a standard relies on it for its manager floor. Imported lazily
    for the same import-cycle reason as `get_router()`."""
    from app.modules.compliance.service import validate_fallback_group_deletion

    return validate_fallback_group_deletion(db, org_group_id)


# `ModuleOrgBundleHooks` / `ModuleProjectBundleHooks` (see `export`): each a thin wrapper delegating to `export.py`,
# imported lazily to avoid an import cycle.
def _export_org_data(db: Session, org: Organization) -> dict[str, Any]:
    from app.modules.compliance.export import export_org_data

    return export_org_data(db, org)


def _import_org_data(
    db: Session, org: Organization, data: dict[str, Any], users: UserResolver, warnings: BundleImportWarnings,
    resolutions: dict[str, str] | None,
) -> None:
    from app.modules.compliance.export import import_org_data

    import_org_data(db, org, data, users, warnings, resolutions)


def _compute_org_merge_conflicts(db: Session, target_org: Organization, data: dict[str, Any]) -> list[dict[str, Any]]:
    from app.modules.compliance.export import compute_org_merge_conflicts

    return compute_org_merge_conflicts(db, target_org, data)


def _summarize_org_merge(
    data: dict[str, Any], conflicts: list[dict[str, Any]], resolutions: dict[str, str]
) -> dict[str, int]:
    from app.modules.compliance.export import summarize_org_merge

    return summarize_org_merge(data, conflicts, resolutions)


def _export_project_data(db: Session, project: Project) -> tuple[dict[str, Any], dict[UUID, FileAsset]]:
    from app.modules.compliance.export import export_project_data

    return export_project_data(db, project)


def _import_project_data(
    db: Session, project: Project, data: dict[str, Any], file_bytes_by_ref: dict[str, bytes],
    current_user: User, users: UserResolver, warnings: BundleImportWarnings,
) -> None:
    from app.modules.compliance.export import import_project_data

    import_project_data(db, project, data, file_bytes_by_ref, current_user, users, warnings)


def _reset_for_template(data: dict[str, Any]) -> None:
    from app.modules.compliance.export import reset_for_template

    reset_for_template(data)


def _run_evidence_expiry_notifications(db: Session) -> None:
    from app.modules.compliance.scheduler import send_evidence_expiry_notifications

    send_evidence_expiry_notifications(db)


def _run_required_action_due_notifications(db: Session) -> None:
    from app.modules.compliance.scheduler import send_required_action_due_notifications

    send_required_action_due_notifications(db)


def _run_target_date_notifications(db: Session) -> None:
    from app.modules.compliance.scheduler import send_target_date_notifications

    send_target_date_notifications(db)


def _artefact_ids_in_organization(db: Session, organization_id: UUID) -> set[UUID]:
    """`ModuleDefinition.artefact_ids_in_organization`: every piece of
    evidence, project compliance requirement and required-action assessment
    in the organisation's projects, plus every clause of the organisation's
    own standards, for org deletion's polymorphic cleanup."""
    from sqlalchemy import select

    from app.models.project import Project
    from app.modules.compliance.models import (
        ComplianceEvidence,
        ComplianceRequiredActionAssessment,
        ComplianceRequirement,
        ComplianceStandard,
        ComplianceStandardVersion,
        ProjectCompliance,
        ProjectComplianceRequirement,
    )

    project_ids = select(Project.id).where(Project.organization_id == organization_id)
    requirement_ids = select(ProjectComplianceRequirement.id).join(
        ProjectCompliance, ProjectCompliance.id == ProjectComplianceRequirement.project_compliance_id
    ).where(ProjectCompliance.project_id.in_(project_ids))
    ids = set(db.scalars(select(ComplianceEvidence.id).where(ComplianceEvidence.project_id.in_(project_ids))).all())
    ids.update(db.scalars(
        select(ComplianceRequirement.id)
        .join(ComplianceStandardVersion, ComplianceStandardVersion.id == ComplianceRequirement.standard_version_id)
        .join(ComplianceStandard, ComplianceStandard.id == ComplianceStandardVersion.standard_id)
        .where(ComplianceStandard.organization_id == organization_id)
    ).all())
    ids.update(db.scalars(requirement_ids).all())
    ids.update(db.scalars(select(ComplianceRequiredActionAssessment.id).where(
        ComplianceRequiredActionAssessment.project_compliance_requirement_id.in_(requirement_ids)
    )).all())
    return ids


# Hand-written agent usage guidance, embedded in the MCP skill (see ModuleDefinition.mcp_guidance).
_MCP_GUIDANCE = (Path(__file__).parent / "mcp_guidance.md").read_text(encoding="utf-8")


# Where each Compliance notification opens (`ModuleDefinition.notification_targets`). The types are members of core's
# `NotificationType` enum (they predate the registry), so the module owns their targets rather than core naming them.
# A project assignment, target date, review or new standard version opens the project's Compliance page, where the
# assignment is managed; a standard-level review or a grant on a standard opens the standard; evidence opens its record.
_NOTIFICATION_TARGETS: dict[str, tuple[str, ...]] = {
    **{
        key: ("project_compliance",)
        for key in (
            "compliance_approval_requested", "compliance_assessment_rejected", "compliance_approval_invalidated",
            "compliance_requirement_non_compliant", "compliance_required_action_due_soon",
            "compliance_required_action_overdue", "compliance_assignment_created",
            "compliance_target_date_approaching", "compliance_target_date_exceeded",
            "compliance_standard_update_review_needed",
        )
    },
    "compliance_evidence_expiring_soon": ("record",),
    "compliance_evidence_expired": ("record",),
    "compliance_review_due": ("project_compliance", "standard"),
    "compliance_review_overdue": ("project_compliance", "standard"),
    "permission_granted": ("standard",),
}

MODULE_DEFINITION = ModuleDefinition(
    key=COMPLIANCE_MODULE_KEY,
    shell_reads=(PageRead("/api/v1/compliance/nav-visibility"),),
    no_screen=NO_SCREEN,
    interface_gaps=INTERFACE_GAPS,
    activity_metadata_types=dict.fromkeys((
        "project_compliance", "compliance_review", "compliance_standard", "compliance_standard_version",
        "compliance_standard_default_exclusion", "compliance_requirement_mapping", "compliance_mapping_relationship_type",
        "compliance_required_action", "compliance_org_settings",
    ), "structure"),
    name="Compliance",
    description=(
        "Manage compliance standards, requirements, and required actions, and assess project "
        "compliance against them."
    ),
    version="0.1.0",
    default_enabled=True,
    implemented=True,
    get_router=get_router,
    get_project_router=get_project_router,
    get_global_router=get_global_router,
    approval_gates=ASSESSMENT_APPROVAL_GATES,
    configuration_checks=CONFIGURATION_CHECKS,
    lifecycles=LIFECYCLES,
    record_rights=RECORD_RIGHTS,
    no_record_rights={
        "compliance_requirement": "A standard's requirement is shown on the page of its standard, which reads the organisation's own access.",
        "project_compliance_requirement": "An assessment is opened inside its standard's checklist, whose response states what the person may do.",
        "compliance_required_action_assessment": "A required action's assessment is part of the assessment it belongs to.",
    },
    not_abandonable=NOT_ABANDONABLE,
    approved_change={"project_compliance_requirement": "reassessment", ARTEFACT_TYPE_EVIDENCE: "in_place"},
    no_lifecycle={
        "compliance_requirement": (
            "A requirement of a standard version has no status of its own: its version is Draft, Active or Withdrawn, "
            "an immutability switch of the organisation's standard."
        ),
        "compliance_required_action_assessment": (
            "A required action's assessment is complete or not, with a due date; it has no path of steps."
        ),
    },
    review_adapters={REVIEW_ARTEFACT_TYPE: COMPLIANCE_REVIEW_ADAPTER},
    models_import_path="app.modules.compliance.models",
    migrations_dir="app/modules/compliance/migrations",
    # One tile per standard assigned to the project (and, where widened, its related projects); the frontend renders it.
    overview_widgets={
        "standards_status": OverviewWidgetType(
            label="Compliance standards",
            description="One tile for each compliance standard assigned to the project, with its percentage compliant.",
            width=12, height=2, in_default_layout=True,
        ),
    },
    # The organisation's compliance posture as dashboard widgets (they replace the former separate dashboard page); the
    # frontend renders them from the module's own organisation endpoints.
    org_overview_widgets={
        "summary": OverviewWidgetType(
            label="Compliance summary",
            description=(
                "Standards in use, overall compliance, and how many projects are non-compliant or have outstanding "
                "actions, evidence or reviews."
            ),
            width=12, height=3, in_default_layout=True,
        ),
        "attention": OverviewWidgetType(
            label="Compliance attention",
            description="The standards with the most outstanding issues, upcoming reviews and recently changed assessments.",
            width=12, height=5,
        ),
    },
    resolve_file_owner_project_id=resolve_file_owner_project_id,
    on_artefact_changed=_on_artefact_changed,
    artefact_dependents=_artefact_dependents,
    on_org_created=_seed_org_defaults,
    project_nav_visible=_project_nav_visible,
    on_project_created=_reconcile_new_project,
    validate_org_group_member_removal=_validate_org_group_member_removal,
    validate_org_group_deletion=_validate_org_group_deletion,
    artefact_types=_ARTEFACT_TYPES,
    record_tables=RECORD_TABLES,
    scaling_probes=SCALING_PROBES,
    seed_hooks=(
        SeedHook("demo", "records", "app.modules.compliance.seed_demo:seed_records", 10),
        SeedHook("demo", "summary", "app.modules.compliance.seed_demo:seed_summary", 10),
        SeedHook("e2e", "records", "app.modules.compliance.seed_e2e:seed_records", 10),
        SeedHook("e2e", "summary", "app.modules.compliance.seed_e2e:seed_summary", 10),
        SeedHook("repo_demo", "records", "app.modules.compliance.seed_demo:seed_repo_records", 20),
    ),
    perf_generators={
        "compliance_requirement": PerfDatasetGenerator(generate=generate_compliance_requirements, order=200),
        "project_compliance_requirement": PerfDatasetGenerator(generate=generate_project_compliance, order=210),
        "compliance_required_action_assessment": PerfDatasetGenerator(generate=generate_required_action_assessments, order=220),
        "compliance_evidence": PerfDatasetGenerator(generate=generate_evidence, order=230),
    },
    not_importable=NOT_IMPORTABLE,
    not_copyable=NOT_COPYABLE,
    not_creatable_from_links=NOT_CREATABLE_FROM_LINKS,
    not_placeable=NOT_PLACEABLE,
    artefact_summary_providers=ARTEFACT_SUMMARY_PROVIDERS,
    search_providers=SEARCH_PROVIDERS,
    markdown_fields=MARKDOWN_FIELDS,
    plain_text_fields=PLAIN_TEXT_FIELDS,
    report_fields=REPORT_FIELDS,
    record_attachments=RECORD_ATTACHMENTS,
    no_record_attachments=NO_RECORD_ATTACHMENTS,
    report_starter_sections=REPORT_STARTER_SECTIONS,
    search_scopes=SEARCH_SCOPES,
    default_code_prefixes={ARTEFACT_TYPE_EVIDENCE: EVIDENCE_CODE_PREFIX},
    no_code_prefix={
        "compliance_requirement": "A compliance requirement is identified by its clause reference in the standard, not a PREFIX-nnn code.",
        "project_compliance_requirement": "A project's compliance requirement is the standard's requirement as applied; it has no code of its own.",
        "compliance_required_action_assessment": "An assessment belongs 1:1 to a required action and is identified through it.",
    },
    artefact_type_labels=ARTEFACT_TYPE_LABELS,
    artefact_ids_in_organization=_artefact_ids_in_organization,
    principal_references=_PRINCIPAL_REFERENCES,
    notification_targets=_NOTIFICATION_TARGETS,
    notification_target_kinds=("project_compliance", "standard"),
    entity_scopes={
        "standard": EntityScopeDefinition(
            resolve_organization_id=_resolve_standard_organization_id,
            label="Standard",
            list_entities=_list_standards_for_entity_scope,
        ),
    },
    org_bundle_hooks=ModuleOrgBundleHooks(
        export=_export_org_data,
        import_=_import_org_data,
        compute_merge_conflicts=_compute_org_merge_conflicts,
        merge_resolution_choices=_ORG_MERGE_RESOLUTION_CHOICES,
        summarize_merge=_summarize_org_merge,
    ),
    project_bundle_hooks=ModuleProjectBundleHooks(
        export=_export_project_data,
        import_=_import_project_data,
        template_configuration_keys=frozenset({"compliance_default_exclusions"}),
        template_record_keys=frozenset({"compliance_project_compliances", "compliance_evidence", "compliance_requirement_links"}),
        template_reset=_reset_for_template,
    ),
    frontend_manifest=ModuleFrontendManifest(
        tier="installed",
        nav_label="Compliance",
        nav_path=f"/projects/{{project_id}}/modules/{COMPLIANCE_MODULE_KEY}",
        nav_icon="shield-check",
    ),
    scheduled_jobs=(
        ModuleScheduledJob(
            job_id="evidence_expiry_reminders", hour=2, minute=0, run=_run_evidence_expiry_notifications
        ),
        ModuleScheduledJob(
            job_id="required_action_due_reminders", hour=2, minute=30, run=_run_required_action_due_notifications
        ),
        ModuleScheduledJob(job_id="target_date_reminders", hour=2, minute=45, run=_run_target_date_notifications),
    ),
    roles=(
        ModuleRoleDefinition(
            role_key="compliance_manager",
            name="Compliance Manager",
            description=(
                "Creates and manages compliance standards, versions, requirements, and required "
                "actions; assigns standards to projects; views compliance across projects."
            ),
            scope="org",
            # The broadest role of the module, so it holds every level on every registered artefact type (§3: full
            # organisation-wide compliance management).
            permissions=(
                COMPLIANCE_CLAUSE_VIEW_PERMISSION,
                COMPLIANCE_EVIDENCE_VIEW_PERMISSION,
                COMPLIANCE_EVIDENCE_PROPOSE_CREATE_PERMISSION,
                COMPLIANCE_EVIDENCE_MANAGE_PERMISSION,
                COMPLIANCE_REQUIREMENT_VIEW_PERMISSION,
                COMPLIANCE_REQUIREMENT_PROPOSE_CREATE_PERMISSION,
                COMPLIANCE_REQUIREMENT_MANAGE_PERMISSION,
                COMPLIANCE_REQUIREMENT_APPROVE_BASELINE_PERMISSION,
                COMPLIANCE_ACTION_ASSESSMENT_VIEW_PERMISSION,
                COMPLIANCE_ACTION_ASSESSMENT_MANAGE_PERMISSION,
            ),
        ),
        ModuleRoleDefinition(
            role_key="compliance_officer",
            name="Compliance Officer",
            description=(
                "Modifies compliance assessments, applicability, and evidence, and performs "
                "authorised approval/sign-off for the projects they are assigned to."
            ),
            scope="project",
            # Mapped from the role's responsibilities: evidence create and edit, assessment and applicability
            # (`project_compliance_requirement`), and approval and sign-off (`APPROVE_BASELINE`). The approval
            # endpoints still use `require_module_role`; the permission describes what the role can do.
            permissions=(
                COMPLIANCE_CLAUSE_VIEW_PERMISSION,
                COMPLIANCE_EVIDENCE_VIEW_PERMISSION,
                COMPLIANCE_EVIDENCE_PROPOSE_CREATE_PERMISSION,
                COMPLIANCE_EVIDENCE_MANAGE_PERMISSION,
                COMPLIANCE_REQUIREMENT_VIEW_PERMISSION,
                COMPLIANCE_REQUIREMENT_MANAGE_PERMISSION,
                COMPLIANCE_REQUIREMENT_APPROVE_BASELINE_PERMISSION,
                COMPLIANCE_ACTION_ASSESSMENT_VIEW_PERMISSION,
                COMPLIANCE_ACTION_ASSESSMENT_MANAGE_PERMISSION,
            ),
        ),
        # Standard-scoped working-group roles, distinct from the organisation-wide `compliance_manager` and the
        # project-scoped `compliance_officer`. Both declare `overridden_by=(("org", "compliance_manager"),)` so a
        # Compliance Manager needs no per-standard grant (`services.rbac.user_satisfies_module_role`).
        ModuleRoleDefinition(
            role_key="standards_manager",
            name="Standards Manager",
            description=(
                "Full management of one specific compliance standard — requirements, versions, "
                "publish/retire, and this standard's own member list — scoped to just this "
                "standard rather than every standard in the organisation."
            ),
            scope="standard",
            overridden_by=(("org", "compliance_manager"),),
            resolve_entity_organization_id=_resolve_standard_organization_id,
            # `MANAGE` for draft content editing, `APPROVE_BASELINE` for publish and retire. No atom exists for the
            # standard's member list, which stays `require_module_role`-only (see `service.py` on why these atoms reuse
            # `project_compliance_requirement`).
            permissions=(
                COMPLIANCE_REQUIREMENT_VIEW_PERMISSION,
                COMPLIANCE_STANDARD_CONTENT_MANAGE_PERMISSION,
                COMPLIANCE_STANDARD_CONTENT_APPROVE_BASELINE_PERMISSION,
            ),
        ),
        ModuleRoleDefinition(
            role_key="standards_contributor",
            name="Standards Contributor",
            description=(
                "May edit a draft version's requirements and required actions on one specific "
                "compliance standard, but may not publish/retire a version or manage the "
                "standard's own member list."
            ),
            scope="standard",
            overridden_by=(("org", "compliance_manager"),),
            resolve_entity_organization_id=_resolve_standard_organization_id,
            # No `APPROVE_BASELINE`: the level distinction keeps this role from publishing or retiring a version.
            permissions=(
                COMPLIANCE_REQUIREMENT_VIEW_PERMISSION,
                COMPLIANCE_STANDARD_CONTENT_MANAGE_PERMISSION,
            ),
        ),
    ),
    mcp_guidance=_MCP_GUIDANCE,
    mcp_record_types=with_mcp_parts(MCP_RECORD_TYPES, MCP_PARTS),
    mcp_settings=MCP_SETTINGS,
    mcp_vocabularies=MCP_VOCABULARIES,
    mcp_kept_typed=MCP_KEPT_TYPED,
    mcp_retire_report_tools=True,
    no_mcp_record_type=NO_MCP_RECORD_TYPE,
    configuration_sections=CONFIGURATION_SECTIONS,
    mcp_tools=(
        McpToolDefinition(
            name="list_standards",
            description="Lists an organisation's compliance standards.",
            method="GET",
            path_template=f"{_ROUTER_PREFIX}/standards",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation whose compliance standards to list."},
            ],
        ),
        McpToolDefinition(
            name="get_standard_version",
            description="Fetches a single version of a compliance standard.",
            method="GET",
            path_template=f"{_ROUTER_PREFIX}/standards/{{standard_id}}/versions/{{version_id}}",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation that owns the standard."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The compliance standard."},
                {"name": "version_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The specific version of the standard."},
            ],
        ),
        McpToolDefinition(
            name="list_requirements",
            description="Lists the requirements defined in one version of a compliance standard.",
            method="GET",
            path_template=f"{_ROUTER_PREFIX}/standards/{{standard_id}}/versions/{{version_id}}/requirements",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation that owns the standard."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The compliance standard."},
                {"name": "version_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The specific version of the standard whose requirements to list."},
            ],
        ),
        McpToolDefinition(
            name="get_project_status",
            description=(
                "Gets a project's overall compliance status against each of its currently "
                "assigned, active compliance standards — total/applicable/non-applicable requirement "
                "counts, a per-status breakdown, the calculated compliance percentage, and the "
                "overall compliance/approval state."
            ),
            method="GET",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/status",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The project whose compliance status to get."},
            ],
        ),
        McpToolDefinition(
            name="list_non_compliant_requirements",
            description=(
                "Lists every applicable, Non-Compliant requirement across a project's active "
                "compliance standard assignments."
            ),
            method="GET",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/non-compliant-requirements",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The project whose non-compliant requirements to list."},
            ],
        ),
        McpToolDefinition(
            name="list_expiring_evidence",
            description=(
                "Lists a project's supporting evidence that has not ended that is approaching or has "
                "already passed its expiry date."
            ),
            method="GET",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/expiring-evidence",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The project whose expiring/expired evidence to list."},
            ],
        ),
        McpToolDefinition(
            name="list_pending_approvals",
            description=(
                "Lists every requirement currently awaiting formal approval/sign-off across a "
                "project's active compliance standard assignments."
            ),
            method="GET",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/pending-approvals",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The project whose pending compliance approvals to list."},
            ],
        ),
        McpToolDefinition(
            name="list_reviews_due",
            description=(
                "Lists every scheduled compliance review, standard-level or project-level, that is "
                "currently due or overdue for a project — its own project-level reviews plus any "
                "review of a standard it is assigned to."
            ),
            method="GET",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/reviews-due",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The project whose due/overdue compliance reviews to list."},
            ],
        ),
        McpToolDefinition(
            name="list_requirement_mappings",
            description=(
                "Lists the cross-standard/cross-version mapping links for one compliance requirement, "
                "visible from either side of each mapping."
            ),
            method="GET",
            path_template=(
                f"{_ROUTER_PREFIX}/standards/{{standard_id}}/versions/{{version_id}}/requirements/"
                "{requirement_id}/mappings"
            ),
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation that owns the standard."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The compliance standard."},
                {"name": "version_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The specific version of the standard the requirement belongs to."},
                {"name": "requirement_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The requirement whose mapping links to list."},
            ],
        ),
        McpToolDefinition(
            name="get_standard_version_diff",
            description=(
                "Computes the added/removed/modified/replaced/re-mapped requirement diff between two "
                "versions of a compliance standard."
            ),
            method="GET",
            path_template=f"{_ROUTER_PREFIX}/standards/{{standard_id}}/versions/{{version_id}}/diff/{{other_version_id}}",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation that owns the standard."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The compliance standard."},
                {"name": "version_id", "type": "uuid", "required": True, "in": "path",
                 "description": "One of the two versions to diff (order does not matter)."},
                {"name": "other_version_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The other of the two versions to diff (order does not matter)."},
            ],
        ),
        # Write tools for the organisation-scoped mutating endpoints of `router.py`. Not declared: `import_standard`
        # (file upload) and the standard member and group role endpoints (RBAC; see the module docstring).
        McpToolDefinition(
            name="update_org_settings",
            description=(
                "Updates this organisation's compliance settings (currently: the fallback group used as this "
                "organisation's default Standards Manager when a standard has no member/group role of its own)."
            ),
            method="PUT",
            path_template=f"{_ROUTER_PREFIX}/settings",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation whose compliance settings to update."},
                {"name": "default_standards_manager_group_id", "type": "uuid", "required": False, "in": "body",
                 "description": "Organisation group to fall back to as Standards Manager, or null to unset.", "nullable": True},
            ],
        ),
        McpToolDefinition(
            name="create_standard",
            description="Creates a new compliance standard, along with its mandatory first (draft) version.",
            method="POST",
            path_template=f"{_ROUTER_PREFIX}/standards",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation to create the standard in."},
                {"name": "reference", "type": "string", "required": True, "in": "body",
                 "description": "Short unique reference/code for the standard."},
                {"name": "name", "type": "string", "required": True, "in": "body", "description": "The standard's name."},
                {"name": "description", "type": "string", "required": False, "in": "body",
                 "description": "Free-text description."},
                {"name": "issuing_organisation", "type": "string", "required": False, "in": "body",
                 "description": "The body that issues/owns this standard (e.g. ISO, NIST)."},
                _principal_param("owner", "owns this standard (defaults to you)", org_only=True),
                {"name": "initial_version_label", "type": "string", "required": True, "in": "body",
                 "description": "Label for the standard's mandatory first (draft) version."},
                {"name": "initial_version_effective_date", "type": "string", "required": False, "in": "body",
                 "description": "ISO date the first version takes effect, if known."},
                {"name": "initial_version_change_note", "type": "string", "required": False, "in": "body",
                 "description": "Change note for the first version."},
            ],
        ),
        McpToolDefinition(
            name="update_standard",
            description="Updates a compliance standard's name/description/issuing organisation/owner (its reference is immutable).",
            method="PATCH",
            merge=True,
            path_template=f"{_ROUTER_PREFIX}/standards/{{standard_id}}",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation that owns the standard."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path", "description": "The standard to update."},
                {"name": "name", "type": "string", "required": True, "in": "body", "description": "The standard's name."},
                {"name": "description", "type": "string", "required": False, "in": "body", "description": "Free-text description."},
                {"name": "issuing_organisation", "type": "string", "required": False, "in": "body",
                 "description": "The body that issues/owns this standard."},
                _principal_param("owner", "owns this standard", required=True, org_only=True),
            ],
        ),
        McpToolDefinition(
            name="archive_standard",
            description="Withdraws a compliance standard.",
            method="POST",
            path_template=f"{_ROUTER_PREFIX}/standards/{{standard_id}}/archive",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation that owns the standard."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path", "description": "The standard to withdraw."},
            ],
        ),
        McpToolDefinition(
            name="unarchive_standard",
            description="Reinstates a previously withdrawn compliance standard.",
            method="POST",
            path_template=f"{_ROUTER_PREFIX}/standards/{{standard_id}}/unarchive",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation that owns the standard."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path", "description": "The standard to reinstate."},
            ],
        ),
        McpToolDefinition(
            name="update_standard_applicability_default",
            description=(
                "Sets whether a standard applies to every project in the organisation by default "
                "(\"applies_to_all_projects\") or only when a project opts in (\"opt_in\")."
            ),
            method="PATCH",
            path_template=f"{_ROUTER_PREFIX}/standards/{{standard_id}}/applicability-default",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation that owns the standard."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path", "description": "The standard to update."},
                {"name": "applicability_default", "type": "string", "required": True, "in": "body",
                 "description": "One of 'opt_in' or 'applies_to_all_projects'."},
            ],
        ),
        McpToolDefinition(
            name="create_standard_exclusion",
            description="Excepts a specific project out of a standard's 'applies_to_all_projects' default.",
            method="POST",
            path_template=f"{_ROUTER_PREFIX}/standards/{{standard_id}}/exclusions",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation that owns the standard."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path", "description": "The standard to exclude a project from."},
                {"name": "project_id", "type": "uuid", "required": True, "in": "body", "description": "The project to exclude."},
                {"name": "reason", "type": "string", "required": False, "in": "body", "description": "Why this project is excluded."},
            ],
        ),
        McpToolDefinition(
            name="remove_standard_exclusion",
            description="Removes a project's exclusion from a standard's 'applies_to_all_projects' default.",
            method="DELETE",
            path_template=f"{_ROUTER_PREFIX}/standards/{{standard_id}}/exclusions/{{project_id}}",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation that owns the standard."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path", "description": "The standard."},
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project whose exclusion to remove."},
            ],
        ),
        McpToolDefinition(
            name="create_standard_version",
            description="Creates a new draft version of a standard, optionally cloning another version's full requirement tree.",
            method="POST",
            path_template=f"{_ROUTER_PREFIX}/standards/{{standard_id}}/versions",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation that owns the standard."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path", "description": "The standard to create a new version of."},
                {"name": "version_label", "type": "string", "required": True, "in": "body", "description": "Label for the new version."},
                {"name": "effective_date", "type": "string", "required": False, "in": "body", "description": "ISO date the version takes effect."},
                {"name": "change_note", "type": "string", "required": False, "in": "body", "description": "Change note for this version."},
                {"name": "clone_from_version_id", "type": "uuid", "required": False, "in": "body",
                 "description": "Version to deep-copy the requirement tree from, if any."},
            ],
        ),
        McpToolDefinition(
            name="update_standard_version",
            description="Updates a standard version's editable summary (the only field still editable once a version leaves draft).",
            method="PATCH", replaces=True,
            path_template=f"{_ROUTER_PREFIX}/standards/{{standard_id}}/versions/{{version_id}}",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation that owns the standard."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path", "description": "The standard."},
                {"name": "version_id", "type": "uuid", "required": True, "in": "path", "description": "The version to update."},
                {"name": "summary", "type": "string", "required": False, "in": "body", "description": "The version's editable summary."},
            ],
        ),
        McpToolDefinition(
            name="publish_standard_version",
            description="Publishes a draft standard version, making it the standard's current published version.",
            method="POST",
            path_template=f"{_ROUTER_PREFIX}/standards/{{standard_id}}/versions/{{version_id}}/publish",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation that owns the standard."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path", "description": "The standard."},
                {"name": "version_id", "type": "uuid", "required": True, "in": "path", "description": "The draft version to publish."},
            ],
        ),
        McpToolDefinition(
            name="retire_standard_version",
            description="Retires a published standard version.",
            method="POST",
            path_template=f"{_ROUTER_PREFIX}/standards/{{standard_id}}/versions/{{version_id}}/retire",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation that owns the standard."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path", "description": "The standard."},
                {"name": "version_id", "type": "uuid", "required": True, "in": "path", "description": "The published version to retire."},
            ],
        ),
        McpToolDefinition(
            name="create_requirement",
            description="Creates a new requirement in a draft standard version.",
            method="POST",
            path_template=f"{_ROUTER_PREFIX}/standards/{{standard_id}}/versions/{{version_id}}/requirements",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation that owns the standard."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path", "description": "The standard."},
                {"name": "version_id", "type": "uuid", "required": True, "in": "path", "description": "The draft version to add the requirement to."},
                {"name": "parent_requirement_id", "type": "uuid", "required": False, "in": "body",
                 "description": "Parent requirement, for a nested requirement."},
                {"name": "reference", "type": "string", "required": False, "in": "body", "description": "Short reference/code for the requirement."},
                {"name": "name", "type": "string", "required": True, "in": "body", "description": "The requirement's name."},
                {"name": "description", "type": "string", "required": False, "in": "body", "description": "Free-text description."},
                {"name": "reasoning", "type": "string", "required": False, "in": "body", "description": "Why this requirement exists."},
            ],
        ),
        McpToolDefinition(
            name="update_requirement",
            description="Updates a requirement's reference/name/description/reasoning in a draft standard version.",
            method="PATCH",
            merge=True,
            path_template=(
                f"{_ROUTER_PREFIX}/standards/{{standard_id}}/versions/{{version_id}}/requirements/{{requirement_id}}"
            ),
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation that owns the standard."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path", "description": "The standard."},
                {"name": "version_id", "type": "uuid", "required": True, "in": "path", "description": "The draft version."},
                {"name": "requirement_id", "type": "uuid", "required": True, "in": "path", "description": "The requirement to update."},
                {"name": "reference", "type": "string", "required": False, "in": "body", "description": "Short reference/code for the requirement."},
                {"name": "name", "type": "string", "required": True, "in": "body", "description": "The requirement's name."},
                {"name": "description", "type": "string", "required": False, "in": "body", "description": "Free-text description."},
                {"name": "reasoning", "type": "string", "required": False, "in": "body", "description": "Why this requirement exists."},
            ],
        ),
        McpToolDefinition(
            name="clarify_requirement",
            description=(
                "Makes a non-substantive clarification edit to a requirement that already belongs to a "
                "published version; requires a clarification note."
            ),
            method="PATCH",
            merge=True,
            merge_path=(
                f"{_ROUTER_PREFIX}/standards/{{standard_id}}/versions/{{version_id}}/requirements/{{requirement_id}}"
            ),
            path_template=(
                f"{_ROUTER_PREFIX}/standards/{{standard_id}}/versions/{{version_id}}/requirements/"
                "{requirement_id}/clarify"
            ),
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation that owns the standard."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path", "description": "The standard."},
                {"name": "version_id", "type": "uuid", "required": True, "in": "path", "description": "The published version."},
                {"name": "requirement_id", "type": "uuid", "required": True, "in": "path", "description": "The requirement to clarify."},
                {"name": "reference", "type": "string", "required": False, "in": "body", "description": "Short reference/code for the requirement."},
                {"name": "name", "type": "string", "required": True, "in": "body", "description": "The requirement's name."},
                {"name": "description", "type": "string", "required": False, "in": "body", "description": "Free-text description."},
                {"name": "reasoning", "type": "string", "required": False, "in": "body", "description": "Why this requirement exists."},
                {"name": "clarification_note", "type": "string", "required": True, "in": "body",
                 "description": "Mandatory note explaining this non-substantive clarification."},
            ],
        ),
        McpToolDefinition(
            name="delete_requirement",
            description="Deletes a requirement from a draft standard version.",
            method="DELETE",
            path_template=(
                f"{_ROUTER_PREFIX}/standards/{{standard_id}}/versions/{{version_id}}/requirements/{{requirement_id}}"
            ),
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation that owns the standard."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path", "description": "The standard."},
                {"name": "version_id", "type": "uuid", "required": True, "in": "path", "description": "The draft version."},
                {"name": "requirement_id", "type": "uuid", "required": True, "in": "path", "description": "The requirement to delete."},
            ],
        ),
        McpToolDefinition(
            name="move_requirement",
            description="Changes a requirement's place among its siblings in a draft standard version, by `position` or by `direction`.",
            method="POST",
            path_template=(
                f"{_ROUTER_PREFIX}/standards/{{standard_id}}/versions/{{version_id}}/requirements/"
                "{requirement_id}/move"
            ),
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation that owns the standard."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path", "description": "The standard."},
                {"name": "version_id", "type": "uuid", "required": True, "in": "path", "description": "The draft version."},
                {"name": "requirement_id", "type": "uuid", "required": True, "in": "path", "description": "The requirement to move."},
                *_MOVE_PARAMS,
            ],
        ),
        McpToolDefinition(
            name="create_required_action",
            description="Creates a required action under a requirement in a draft standard version.",
            method="POST",
            path_template=(
                f"{_ROUTER_PREFIX}/standards/{{standard_id}}/versions/{{version_id}}/requirements/"
                "{requirement_id}/required-actions"
            ),
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation that owns the standard."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path", "description": "The standard."},
                {"name": "version_id", "type": "uuid", "required": True, "in": "path", "description": "The draft version."},
                {"name": "requirement_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The requirement to add a required action to."},
                {"name": "action_type_id", "type": "uuid", "required": True, "in": "body",
                 "description": "This organisation's action type for the action."},
                {"name": "name", "type": "string", "required": True, "in": "body", "description": "The required action's name."},
                {"name": "description", "type": "string", "required": False, "in": "body", "description": "Free-text description."},
                {"name": "is_mandatory", "type": "boolean", "required": False, "in": "body",
                 "description": "Whether this action is mandatory (default true)."},
            ],
        ),
        McpToolDefinition(
            name="update_required_action",
            description="Updates a required action in a draft standard version.",
            method="PATCH",
            merge=True,
            path_template=(
                f"{_ROUTER_PREFIX}/standards/{{standard_id}}/versions/{{version_id}}/requirements/"
                "{requirement_id}/required-actions/{action_id}"
            ),
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation that owns the standard."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path", "description": "The standard."},
                {"name": "version_id", "type": "uuid", "required": True, "in": "path", "description": "The draft version."},
                {"name": "requirement_id", "type": "uuid", "required": True, "in": "path", "description": "The requirement."},
                {"name": "action_id", "type": "uuid", "required": True, "in": "path", "description": "The required action to update."},
                {"name": "action_type_id", "type": "uuid", "required": True, "in": "body",
                 "description": "This organisation's action type for the action."},
                {"name": "name", "type": "string", "required": True, "in": "body", "description": "The required action's name."},
                {"name": "description", "type": "string", "required": False, "in": "body", "description": "Free-text description."},
                {"name": "is_mandatory", "type": "boolean", "required": False, "in": "body", "description": "Whether this action is mandatory."},
            ],
        ),
        McpToolDefinition(
            name="delete_required_action",
            description="Deletes a required action from a draft standard version.",
            method="DELETE",
            path_template=(
                f"{_ROUTER_PREFIX}/standards/{{standard_id}}/versions/{{version_id}}/requirements/"
                "{requirement_id}/required-actions/{action_id}"
            ),
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation that owns the standard."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path", "description": "The standard."},
                {"name": "version_id", "type": "uuid", "required": True, "in": "path", "description": "The draft version."},
                {"name": "requirement_id", "type": "uuid", "required": True, "in": "path", "description": "The requirement."},
                {"name": "action_id", "type": "uuid", "required": True, "in": "path", "description": "The required action to delete."},
            ],
        ),
        McpToolDefinition(
            name="move_required_action",
            description="Changes a required action's place among its siblings in a draft standard version, by `position` or by `direction`.",
            method="POST",
            path_template=(
                f"{_ROUTER_PREFIX}/standards/{{standard_id}}/versions/{{version_id}}/requirements/"
                "{requirement_id}/required-actions/{action_id}/move"
            ),
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation that owns the standard."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path", "description": "The standard."},
                {"name": "version_id", "type": "uuid", "required": True, "in": "path", "description": "The draft version."},
                {"name": "requirement_id", "type": "uuid", "required": True, "in": "path", "description": "The requirement."},
                {"name": "action_id", "type": "uuid", "required": True, "in": "path", "description": "The required action to move."},
                *_MOVE_PARAMS,
            ],
        ),
        McpToolDefinition(
            name="create_action_type",
            description="Creates a new compliance action type (organisation-scoped vocabulary used by required actions).",
            method="POST",
            path_template=f"{_ROUTER_PREFIX}/action-types",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation to create the action type in."},
                {"name": "name", "type": "string", "required": True, "in": "body", "description": "The action type's name."},
            ],
        ),
        McpToolDefinition(
            name="move_action_type",
            description="Changes a compliance action type's place in its organisation's list, by `position` or by `direction`.",
            method="POST",
            path_template=f"{_ROUTER_PREFIX}/action-types/{{action_type_id}}/move",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path", "description": "The organisation."},
                {"name": "action_type_id", "type": "uuid", "required": True, "in": "path", "description": "The action type to move."},
                *_MOVE_PARAMS,
            ],
        ),
        McpToolDefinition(
            name="rename_action_type",
            description="Renames a compliance action type.",
            method="PATCH",
            path_template=f"{_ROUTER_PREFIX}/action-types/{{action_type_id}}",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path", "description": "The organisation."},
                {"name": "action_type_id", "type": "uuid", "required": True, "in": "path", "description": "The action type to rename."},
                {"name": "name", "type": "string", "required": True, "in": "body", "description": "The action type's new name."},
            ],
        ),
        McpToolDefinition(
            name="delete_action_type",
            description="Deletes a compliance action type, optionally reassigning its existing required actions to another action type first.",
            method="DELETE",
            path_template=f"{_ROUTER_PREFIX}/action-types/{{action_type_id}}",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path", "description": "The organisation."},
                {"name": "action_type_id", "type": "uuid", "required": True, "in": "path", "description": "The action type to delete."},
                {"name": "reassign_to_id", "type": "uuid", "required": False, "in": "query",
                 "description": "Action type to reassign existing required actions to, if any use this one."},
            ],
        ),
        McpToolDefinition(
            name="create_mapping_relationship_type",
            description="Creates a new cross-standard mapping relationship type (e.g. Equivalent, Replaced).",
            method="POST",
            path_template=f"{_ROUTER_PREFIX}/mapping-relationship-types",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path", "description": "The organisation."},
                {"name": "name", "type": "string", "required": True, "in": "body", "description": "The relationship type's name."},
                {"name": "implies_equivalence", "type": "boolean", "required": False, "in": "body",
                 "description": "Whether a mapping of this type may carry an assessment forward on migration."},
            ],
        ),
        McpToolDefinition(
            name="move_mapping_relationship_type",
            description="Changes a mapping relationship type's place in its organisation's list, by `position` or by `direction`.",
            method="POST",
            path_template=f"{_ROUTER_PREFIX}/mapping-relationship-types/{{relationship_type_id}}/move",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path", "description": "The organisation."},
                {"name": "relationship_type_id", "type": "uuid", "required": True, "in": "path", "description": "The relationship type to move."},
                *_MOVE_PARAMS,
            ],
        ),
        McpToolDefinition(
            name="update_mapping_relationship_type",
            description="Updates a mapping relationship type's name and/or implies_equivalence flag.",
            method="PATCH", replaces=True,
            path_template=f"{_ROUTER_PREFIX}/mapping-relationship-types/{{relationship_type_id}}",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path", "description": "The organisation."},
                {"name": "relationship_type_id", "type": "uuid", "required": True, "in": "path", "description": "The relationship type to update."},
                {"name": "name", "type": "string", "required": True, "in": "body", "description": "The relationship type's name."},
                {"name": "implies_equivalence", "type": "boolean", "required": False, "in": "body",
                 "description": "Whether a mapping of this type may carry an assessment forward on migration."},
            ],
        ),
        McpToolDefinition(
            name="delete_mapping_relationship_type",
            description="Deletes a mapping relationship type, optionally reassigning its existing mappings to another relationship type first.",
            method="DELETE",
            path_template=f"{_ROUTER_PREFIX}/mapping-relationship-types/{{relationship_type_id}}",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path", "description": "The organisation."},
                {"name": "relationship_type_id", "type": "uuid", "required": True, "in": "path", "description": "The relationship type to delete."},
                {"name": "reassign_to_id", "type": "uuid", "required": False, "in": "query",
                 "description": "Relationship type to reassign existing mappings to, if any use this one."},
            ],
        ),
        McpToolDefinition(
            name="create_requirement_mapping",
            description="Creates a cross-standard/cross-version mapping link between two requirements in this organisation.",
            method="POST",
            path_template=f"{_ROUTER_PREFIX}/requirement-mappings",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path", "description": "The organisation."},
                {"name": "from_requirement_id", "type": "uuid", "required": True, "in": "body", "description": "The mapping's source requirement."},
                {"name": "to_requirement_id", "type": "uuid", "required": True, "in": "body", "description": "The mapping's target requirement."},
                {"name": "relationship_type_id", "type": "uuid", "required": True, "in": "body",
                 "description": "The relationship type describing this mapping."},
                {"name": "notes", "type": "string", "required": False, "in": "body", "description": "Free-text notes about this mapping."},
            ],
        ),
        McpToolDefinition(
            name="archive_requirement_mapping",
            description="Archives a requirement mapping.",
            method="POST",
            path_template=f"{_ROUTER_PREFIX}/requirement-mappings/{{mapping_id}}/archive",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path", "description": "The organisation."},
                {"name": "mapping_id", "type": "uuid", "required": True, "in": "path", "description": "The mapping to archive."},
            ],
        ),
        McpToolDefinition(
            name="unarchive_requirement_mapping",
            description="Unarchives a previously archived requirement mapping.",
            method="POST",
            path_template=f"{_ROUTER_PREFIX}/requirement-mappings/{{mapping_id}}/unarchive",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path", "description": "The organisation."},
                {"name": "mapping_id", "type": "uuid", "required": True, "in": "path", "description": "The mapping to unarchive."},
            ],
        ),
        McpToolDefinition(
            name="admin_assign_standard_to_project",
            description=(
                "Assigns a compliance standard version to a project (the org-scoped, Compliance-Manager "
                "administrative path — see 'assign_standard_to_project' for the project-scoped self-service path). Only a "
                "published version can be assigned (409 otherwise): publish a draft with `publish_standard_version` first."
            ),
            method="POST",
            path_template=f"{_ROUTER_PREFIX}/projects/{{project_id}}/project-compliance",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path", "description": "The organisation."},
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project to assign the standard to."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "body", "description": "The standard being assigned."},
                {"name": "standard_version_id", "type": "uuid", "required": True, "in": "body",
                 "description": "The specific version of the standard being assigned."},
                {"name": "target_compliance_date", "type": "string", "required": False, "in": "body",
                 "description": "ISO date the project targets full compliance by."},
            ],
        ),
        McpToolDefinition(
            name="archive_project_compliance",
            description="Archives a project's compliance standard assignment.",
            method="POST",
            path_template=f"{_ROUTER_PREFIX}/projects/{{project_id}}/project-compliance/{{project_compliance_id}}/archive",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path", "description": "The organisation."},
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "project_compliance_id", "type": "uuid", "required": True, "in": "path", "description": "The assignment to archive."},
            ],
        ),
        McpToolDefinition(
            name="unarchive_project_compliance",
            description="Unarchives a previously archived project compliance standard assignment.",
            method="POST",
            path_template=f"{_ROUTER_PREFIX}/projects/{{project_id}}/project-compliance/{{project_compliance_id}}/unarchive",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path", "description": "The organisation."},
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "project_compliance_id", "type": "uuid", "required": True, "in": "path", "description": "The assignment to unarchive."},
            ],
        ),
        McpToolDefinition(
            name="create_standard_review",
            description="Schedules a new review of a compliance standard itself (not a specific project's assignment).",
            method="POST",
            path_template=f"{_ROUTER_PREFIX}/standards/{{standard_id}}/reviews",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path", "description": "The organisation."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path", "description": "The standard to schedule a review for."},
                {"name": "frequency_label", "type": "string", "required": True, "in": "body",
                 "description": "Human-readable review frequency label."},
                {"name": "recurrence_days", "type": "integer", "required": False, "in": "body",
                 "description": "Days between recurrences, if recurring."},
                {"name": "next_due_date", "type": "string", "required": True, "in": "body", "description": "ISO date this review is next due."},
                _principal_param("owner", "owns this review", org_only=True),
                {"name": "notes", "type": "string", "required": False, "in": "body", "description": "Free-text notes."},
            ],
        ),
        McpToolDefinition(
            name="update_standard_review",
            description="Updates a scheduled (not yet completed) standard-level review.",
            method="PATCH",
            merge=True,
            path_template=f"{_ROUTER_PREFIX}/standards/{{standard_id}}/reviews/{{review_id}}",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path", "description": "The organisation."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path", "description": "The standard."},
                {"name": "review_id", "type": "uuid", "required": True, "in": "path", "description": "The review to update."},
                {"name": "frequency_label", "type": "string", "required": True, "in": "body",
                 "description": "Human-readable review frequency label."},
                {"name": "recurrence_days", "type": "integer", "required": False, "in": "body",
                 "description": "Days between recurrences, if recurring."},
                {"name": "next_due_date", "type": "string", "required": True, "in": "body", "description": "ISO date this review is next due."},
                _principal_param("owner", "owns this review", org_only=True),
                {"name": "notes", "type": "string", "required": False, "in": "body", "description": "Free-text notes."},
            ],
        ),
        McpToolDefinition(
            name="delete_standard_review",
            description="Deletes a scheduled (not yet completed) standard-level review.",
            method="DELETE",
            path_template=f"{_ROUTER_PREFIX}/standards/{{standard_id}}/reviews/{{review_id}}",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path", "description": "The organisation."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "path", "description": "The standard."},
                {"name": "review_id", "type": "uuid", "required": True, "in": "path", "description": "The review to delete."},
            ],
        ),
        # `complete_standard_review` is not declared: recording a review outcome is MCP-excluded (see the module
        # docstring).
        # Write tools for the project-scoped mutating endpoints of `project_router`. `upload_evidence_attachment` is not
        # declared (file upload); `approve_requirement` and `reject_requirement` are gated by
        # `require_ai_approvals_enabled` when reached through MCP.
        McpToolDefinition(
            name="assign_standard_to_project",
            description=(
                "Assigns a compliance standard version to this project — the default, self-service path a "
                "compliance_officer/PROJECT_MANAGER uses (see 'admin_assign_standard_to_project' for the "
                "org-scoped Compliance-Manager administrative path). Only a published version can be assigned (409 "
                "otherwise): publish a draft with `publish_standard_version` first."
            ),
            method="POST",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/project-compliance",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project to assign the standard to."},
                {"name": "standard_id", "type": "uuid", "required": True, "in": "body", "description": "The standard being assigned."},
                {"name": "standard_version_id", "type": "uuid", "required": True, "in": "body",
                 "description": "The specific version of the standard being assigned."},
                {"name": "target_compliance_date", "type": "string", "required": False, "in": "body",
                 "description": "ISO date the project targets full compliance by."},
            ],
        ),
        McpToolDefinition(
            name="migrate_project_compliance_version",
            description=(
                "Migrates a project's compliance assignment to a newer, published version of the standard it "
                "already tracks, creating a new assignment row and archiving the old one."
            ),
            method="POST",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/project-compliance/{{project_compliance_id}}/migrate-version",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "project_compliance_id", "type": "uuid", "required": True, "in": "path", "description": "The assignment to migrate."},
                {"name": "new_standard_version_id", "type": "uuid", "required": True, "in": "body",
                 "description": "The published version to migrate to."},
                {"name": "confirmed_replacement_requirement_ids", "type": "array", "required": False, "in": "body",
                 "description": "New-version requirement ids to carry an assessment forward for, across a 'replaced' mapping that permits it."},
            ],
        ),
        McpToolDefinition(
            name="update_requirement_applicability",
            description="Sets a project requirement's explicit applicability decision (applicable / not_applicable / unset).",
            method="PATCH",
            merge=True,
            merge_path=(
                f"{_PROJECT_ROUTER_PREFIX}/project-compliance/{{project_compliance_id}}/requirements/{{pcr_id}}"
            ),
            path_template=(
                f"{_PROJECT_ROUTER_PREFIX}/project-compliance/{{project_compliance_id}}/requirements/"
                "{pcr_id}/applicability"
            ),
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "project_compliance_id", "type": "uuid", "required": True, "in": "path", "description": "The standard assignment."},
                {"name": "pcr_id", "type": "uuid", "required": True, "in": "path", "description": "The project compliance requirement to update."},
                {"name": "applicability", "type": "string", "required": True, "in": "body", "description": "The applicability decision."},
                {"name": "justification", "type": "string", "required": False, "in": "body",
                 "description": "Required (400 otherwise) when applicability is 'not_applicable'."},
            ],
        ),
        McpToolDefinition(
            name="update_requirement_assessment",
            description="Sets a project requirement's compliance status (compliant / non_compliant / not_assessed).",
            method="PATCH",
            merge=True,
            merge_path=(
                f"{_PROJECT_ROUTER_PREFIX}/project-compliance/{{project_compliance_id}}/requirements/{{pcr_id}}"
            ),
            path_template=(
                f"{_PROJECT_ROUTER_PREFIX}/project-compliance/{{project_compliance_id}}/requirements/"
                "{pcr_id}/assessment"
            ),
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "project_compliance_id", "type": "uuid", "required": True, "in": "path", "description": "The standard assignment."},
                {"name": "pcr_id", "type": "uuid", "required": True, "in": "path", "description": "The project compliance requirement to assess."},
                {"name": "compliance_status", "type": "string", "required": True, "in": "body", "description": "The compliance status."},
                {"name": "justification", "type": "string", "required": False, "in": "body",
                 "description": "Required (400 otherwise) when compliance_status is 'non_compliant'."},
                {"name": "notes", "type": "string", "required": False, "in": "body", "description": "Free-text assessment notes."},
            ],
        ),
        McpToolDefinition(
            name="submit_requirement_for_approval",
            description="Requests formal approval/sign-off for a requirement's current assessment (moves it from Assessed to Pending Approval).",
            method="POST",
            path_template=(
                f"{_PROJECT_ROUTER_PREFIX}/project-compliance/{{project_compliance_id}}/requirements/"
                "{pcr_id}/submit-for-approval"
            ),
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "project_compliance_id", "type": "uuid", "required": True, "in": "path", "description": "The standard assignment."},
                {"name": "pcr_id", "type": "uuid", "required": True, "in": "path", "description": "The project compliance requirement to submit."},
            ],
        ),
        McpToolDefinition(
            name="approve_requirement",
            description=(
                "Formally approves/signs off a requirement's assessment. Reached through MCP only when this "
                "project's and its organisation's AI-approval opt-in are both enabled."
            ),
            method="POST",
            path_template=(
                f"{_PROJECT_ROUTER_PREFIX}/project-compliance/{{project_compliance_id}}/requirements/"
                "{pcr_id}/approve"
            ),
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "project_compliance_id", "type": "uuid", "required": True, "in": "path", "description": "The standard assignment."},
                {"name": "pcr_id", "type": "uuid", "required": True, "in": "path", "description": "The project compliance requirement to approve."},
                {"name": "decision_note", "type": "string", "required": False, "in": "body", "description": "Optional note explaining the approval."},
            ],
        ),
        McpToolDefinition(
            name="reject_requirement",
            description=(
                "Formally rejects a requirement's assessment (a decision_note is required). Reached through MCP "
                "only when this project's and its organisation's AI-approval opt-in are both enabled."
            ),
            method="POST",
            path_template=(
                f"{_PROJECT_ROUTER_PREFIX}/project-compliance/{{project_compliance_id}}/requirements/"
                "{pcr_id}/reject"
            ),
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "project_compliance_id", "type": "uuid", "required": True, "in": "path", "description": "The standard assignment."},
                {"name": "pcr_id", "type": "uuid", "required": True, "in": "path", "description": "The project compliance requirement to reject."},
                {"name": "decision_note", "type": "string", "required": False, "in": "body",
                 "description": "Note explaining the rejection; the endpoint 400s if left blank."},
            ],
        ),
        McpToolDefinition(
            name="update_required_action_assessment",
            description="Updates a required action assessment's assignee/due date/notes (not its completion — use complete/uncomplete).",
            method="PATCH",
            merge=True,
            path_template=(
                f"{_PROJECT_ROUTER_PREFIX}/project-compliance/{{project_compliance_id}}/requirements/"
                "{pcr_id}/required-action-assessments/{assessment_id}"
            ),
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "project_compliance_id", "type": "uuid", "required": True, "in": "path", "description": "The standard assignment."},
                {"name": "pcr_id", "type": "uuid", "required": True, "in": "path", "description": "The project compliance requirement."},
                {"name": "assessment_id", "type": "uuid", "required": True, "in": "path", "description": "The required action assessment to update."},
                _principal_param("assignee", "is assigned this required action"),
                {"name": "due_date", "type": "string", "required": False, "in": "body", "description": "ISO due date."},
                {"name": "notes", "type": "string", "required": False, "in": "body", "description": "Free-text notes."},
            ],
        ),
        McpToolDefinition(
            name="complete_required_action_assessment",
            description="Marks a required action assessment completed.",
            method="POST",
            path_template=(
                f"{_PROJECT_ROUTER_PREFIX}/project-compliance/{{project_compliance_id}}/requirements/"
                "{pcr_id}/required-action-assessments/{assessment_id}/complete"
            ),
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "project_compliance_id", "type": "uuid", "required": True, "in": "path", "description": "The standard assignment."},
                {"name": "pcr_id", "type": "uuid", "required": True, "in": "path", "description": "The project compliance requirement."},
                {"name": "assessment_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The required action assessment to complete."},
            ],
        ),
        McpToolDefinition(
            name="uncomplete_required_action_assessment",
            description="Reverts a required action assessment's completion, to correct a mistake.",
            method="POST",
            path_template=(
                f"{_PROJECT_ROUTER_PREFIX}/project-compliance/{{project_compliance_id}}/requirements/"
                "{pcr_id}/required-action-assessments/{assessment_id}/uncomplete"
            ),
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "project_compliance_id", "type": "uuid", "required": True, "in": "path", "description": "The standard assignment."},
                {"name": "pcr_id", "type": "uuid", "required": True, "in": "path", "description": "The project compliance requirement."},
                {"name": "assessment_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The required action assessment to uncomplete."},
            ],
        ),
        McpToolDefinition(
            name="create_evidence",
            description=(
                "Creates a piece of supporting evidence in this project, optionally linking it to "
                "requirements/required-action assessments right away."
            ),
            method="POST",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/evidence",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "title", "type": "string", "required": True, "in": "body", "description": "The evidence's title."},
                {"name": "description", "type": "string", "required": False, "in": "body", "description": "Free-text description."},
                {"name": "issuing_organisation", "type": "string", "required": False, "in": "body",
                 "description": "The body that issued this evidence."},
                {"name": "issued_date", "type": "string", "required": False, "in": "body", "description": "ISO date this evidence was issued."},
                {"name": "expiry_date", "type": "string", "required": False, "in": "body", "description": "ISO date this evidence expires, if any."},
                {"name": "notes", "type": "string", "required": False, "in": "body", "description": "Free-text notes."},
                {"name": "project_compliance_requirement_ids", "type": "array", "required": False, "in": "body",
                 "description": "Project compliance requirement ids to link this evidence to right away."},
                {"name": "required_action_assessment_ids", "type": "array", "required": False, "in": "body",
                 "description": "Required action assessment ids to link this evidence to right away."},
            ],
        ),
        McpToolDefinition(
            name="update_evidence",
            description=(
                "Updates a piece of evidence's title/description/issuing organisation/issued date/notes (its "
                "expiry date can only change via revalidate_evidence)."
            ),
            method="PATCH",
            merge=True,
            path_template=f"{_PROJECT_ROUTER_PREFIX}/evidence/{{evidence_id}}",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "evidence_id", "type": "uuid", "required": True, "in": "path", "description": "The evidence to update."},
                {"name": "title", "type": "string", "required": True, "in": "body", "description": "The evidence's title."},
                {"name": "description", "type": "string", "required": False, "in": "body", "description": "Free-text description."},
                {"name": "issuing_organisation", "type": "string", "required": False, "in": "body",
                 "description": "The body that issued this evidence."},
                {"name": "issued_date", "type": "string", "required": False, "in": "body", "description": "ISO date this evidence was issued."},
                {"name": "notes", "type": "string", "required": False, "in": "body", "description": "Free-text notes."},
            ],
        ),
        McpToolDefinition(
            name="revalidate_evidence",
            description="Records a new expiry date (or a periodic re-confirmation) for a piece of evidence, retaining the previous value as history.",
            method="POST",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/evidence/{{evidence_id}}/revalidate",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "evidence_id", "type": "uuid", "required": True, "in": "path", "description": "The evidence to revalidate."},
                {"name": "new_expiry_date", "type": "string", "required": False, "in": "body",
                 "description": "The evidence's new expiry date, if any."},
                {"name": "justification", "type": "string", "required": False, "in": "body", "description": "Notes explaining this revalidation."},
            ],
        ),
        McpToolDefinition(
            name="link_evidence_to_requirement",
            description="Links existing evidence to an additional project compliance requirement's assessment.",
            method="POST",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/evidence/{{evidence_id}}/requirement-links",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "evidence_id", "type": "uuid", "required": True, "in": "path", "description": "The evidence to link."},
                {"name": "project_compliance_requirement_id", "type": "uuid", "required": True, "in": "body",
                 "description": "The project compliance requirement to link this evidence to."},
            ],
        ),
        McpToolDefinition(
            name="unlink_evidence_from_requirement",
            description="Removes a link between a piece of evidence and a project compliance requirement.",
            method="DELETE",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/evidence/{{evidence_id}}/requirement-links/{{pcr_id}}",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "evidence_id", "type": "uuid", "required": True, "in": "path", "description": "The evidence."},
                {"name": "pcr_id", "type": "uuid", "required": True, "in": "path", "description": "The project compliance requirement to unlink."},
            ],
        ),
        McpToolDefinition(
            name="link_evidence_to_action_assessment",
            description="Links existing evidence to an additional required action assessment.",
            method="POST",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/evidence/{{evidence_id}}/action-links",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "evidence_id", "type": "uuid", "required": True, "in": "path", "description": "The evidence to link."},
                {"name": "required_action_assessment_id", "type": "uuid", "required": True, "in": "body",
                 "description": "The required action assessment to link this evidence to."},
            ],
        ),
        McpToolDefinition(
            name="unlink_evidence_from_action_assessment",
            description="Removes a link between a piece of evidence and a required action assessment.",
            method="DELETE",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/evidence/{{evidence_id}}/action-links/{{assessment_id}}",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "evidence_id", "type": "uuid", "required": True, "in": "path", "description": "The evidence."},
                {"name": "assessment_id", "type": "uuid", "required": True, "in": "path", "description": "The required action assessment to unlink."},
            ],
        ),
        McpToolDefinition(
            name="link_evidence_file",
            description="Links an existing, already-uploaded file resource to a piece of evidence (does not itself upload a file).",
            method="POST",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/evidence/{{evidence_id}}/files/link",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "evidence_id", "type": "uuid", "required": True, "in": "path", "description": "The evidence to attach the file to."},
                {"name": "file_id", "type": "uuid", "required": True, "in": "body", "description": "The existing file resource to link."},
            ],
        ),
        McpToolDefinition(
            name="unlink_evidence_file",
            description="Unlinks a file from a piece of evidence.",
            method="DELETE",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/evidence/{{evidence_id}}/files/{{file_id}}",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "evidence_id", "type": "uuid", "required": True, "in": "path", "description": "The evidence."},
                {"name": "file_id", "type": "uuid", "required": True, "in": "path", "description": "The file to unlink."},
            ],
        ),
        McpToolDefinition(
            name="create_project_review",
            description="Schedules a new review of a project's compliance standard assignment.",
            method="POST",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/project-compliance/{{project_compliance_id}}/reviews",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "project_compliance_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The standard assignment to schedule a review for."},
                {"name": "frequency_label", "type": "string", "required": True, "in": "body",
                 "description": "Human-readable review frequency label."},
                {"name": "recurrence_days", "type": "integer", "required": False, "in": "body",
                 "description": "Days between recurrences, if recurring."},
                {"name": "next_due_date", "type": "string", "required": True, "in": "body", "description": "ISO date this review is next due."},
                _principal_param("owner", "owns this review"),
                {"name": "notes", "type": "string", "required": False, "in": "body", "description": "Free-text notes."},
            ],
        ),
        McpToolDefinition(
            name="update_project_review",
            description="Updates a scheduled (not yet completed) project-level review.",
            method="PATCH",
            merge=True,
            path_template=f"{_PROJECT_ROUTER_PREFIX}/reviews/{{review_id}}",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "review_id", "type": "uuid", "required": True, "in": "path", "description": "The review to update."},
                {"name": "frequency_label", "type": "string", "required": True, "in": "body",
                 "description": "Human-readable review frequency label."},
                {"name": "recurrence_days", "type": "integer", "required": False, "in": "body",
                 "description": "Days between recurrences, if recurring."},
                {"name": "next_due_date", "type": "string", "required": True, "in": "body", "description": "ISO date this review is next due."},
                _principal_param("owner", "owns this review"),
                {"name": "notes", "type": "string", "required": False, "in": "body", "description": "Free-text notes."},
            ],
        ),
        McpToolDefinition(
            name="delete_project_review",
            description="Deletes a scheduled (not yet completed) project-level review.",
            method="DELETE",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/reviews/{{review_id}}",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "review_id", "type": "uuid", "required": True, "in": "path", "description": "The review to delete."},
            ],
        ),
        # `complete_project_review` is deliberately NOT declared as an MCP tool — see
        # the `complete_standard_review` comment above; same reasoning, same pass.
        McpToolDefinition(
            name="link_review_evidence",
            description="Links a piece of this project's evidence to a review.",
            method="POST",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/reviews/{{review_id}}/evidence-links",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "review_id", "type": "uuid", "required": True, "in": "path", "description": "The review to link evidence to."},
                {"name": "evidence_id", "type": "uuid", "required": True, "in": "body", "description": "The evidence to link."},
            ],
        ),
        McpToolDefinition(
            name="unlink_review_evidence",
            description="Removes a link between a review and a piece of evidence.",
            method="DELETE",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/reviews/{{review_id}}/evidence-links/{{evidence_id}}",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path", "description": "The project."},
                {"name": "review_id", "type": "uuid", "required": True, "in": "path", "description": "The review."},
                {"name": "evidence_id", "type": "uuid", "required": True, "in": "path", "description": "The evidence to unlink."},
            ],
        ),
    ) + LOOKUP_TOOLS + report_mcp_tools(REPORT_DEFINITIONS, project_router_prefix=_PROJECT_ROUTER_PREFIX),
    reports=REPORT_DEFINITIONS,
    mcp_id_sources=ID_SOURCES,
)
