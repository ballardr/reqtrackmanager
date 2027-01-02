"""
Module: modules.traceability.module

Registers the Traceability & Governance module through `MODULE_DEFINITION`: ten independently switchable
sub-components in two halves, the permission atoms and roles that administer them, governance profiles with their
organisation and project APIs and bundles, and the engine registration points the later parts plug into.

Registered contributions:
- Frontend: the Traceability project nav entry, shown while a part it serves is in effect; the exception list is a tab
  of the Traceability page, Governance health a tab of the core Project status page, and the policy and profile screens
  administration sections, all registered by the module's `module.ts`.
- Governance health (`health`, `health_router`): the project's figures per record category, reviews due and baseline check
  results, live or from a snapshot; the hourly `health_snapshots` job refreshes interval snapshots. MCP tools and guidance
  (`mcp_tools`, `mcp_guidance.md`) configure governance and read the health.
- The `traceability_exception` record type (`TEX-nnn`), in the `traceability_exceptions` part: its summary, search,
  record table, report fields, evidence, long-text declaration and scaling probe (`exception_records`), its status path,
  review schedule and health figure (`exception_governance`), its dataset generator (`exception_perf`), its requester and
  approver as principal references, its notification types and its bundle entries (`exception_bundle`). It takes no links
  (`not_linkable`).
- The policy a generated performance dataset is measured under (`perf_policy`).
- Traceability matrices (`matrices`, `matrix_view`, `matrix_router`), in the `traceability_matrices` part and
  independent of rules: saved and ad hoc matrices generated from the links, with files, coverage (`coverage`), and on
  every record type's lists the link columns and the **Orphans only** filter (`record_lists`:
  `record_column_contributors`, `record_list_filters`).
- Sub-components: Governance (`lifecycle_policies`, `approval_policies`, `review_policies`, `baseline_policies`,
  `governance_health`, `required_groups`) and Traceability (`traceability_rules`, `traceability_exceptions`,
  `traceability_matrices`, `cross_project_traceability`). An exception and cross-project traceability `require`
  `traceability_rules`: they have no effect while it is off, and their settings are kept.
- `administrative_permissions`: `manage_org_governance`, `manage_project_governance`, `manage_org_traceability`,
  `manage_project_traceability` and `approve_traceability_exceptions`.
- `policy_resolvers` and `profile_contributors`: the lifecycle policy (`lifecycle_policy`) and, with its part, the stage
  workflow policy (`stage_workflow_policy`: the organisation workflow a profile requires of stages), the approval policy
  (`approval_policy`: the roles and groups that may approve a record type), the review policy (`review_policy`: the interval,
  reminder lead and default owner of a record type) and the baseline policy (`baseline_policy`: the checks that run before
  a baseline and the fields a record must have filled) of governance profiles and projects, each in force while its
  sub-component is effective; and the link guard (`link_guard`: refuses a link that breaks a Blocking rule when it is made),
  in force with the rules part.
- `hold_provider` (`hold`): an Enforced profile keeps the module and every part switched on in the projects it applies
  to, and the control of project policy keeps on the parts of the kinds a project is not allowed to define.
- Control of project policy (`definition_control`, `definition_router`): which kinds of policy (lifecycle settings,
  stage workflows, approval, review, baseline, traceability rules, matrices) projects define for themselves, with
  project exemptions; it answers `GovernanceSeam.PROJECT_DEFINITION` and registers the module's own kinds
  (`definition_kinds`).
- `managed_group_providers` (`required_groups`): the organisation groups and defined project groups a profile requires
  of the projects it applies to, granted and locked by core (`services.managed_grants`).
- `baseline_check_providers`: the required-fields, required-approvals and Blocking traceability rule checks
  (`baseline_checks`); a check runs only where a baseline policy enables it, before a baseline or an approval.
- Roles: Governance Manager and Traceability Manager, each as a project role and an organisation role (the organisation
  role also holds the project atom, so it manages every project's policy).

Design decisions:
- Governance profiles (organisation-owned policy sets, `profiles`, `profile_resolution`) are module-level: they serve
  every policy sub-component, so they need only the module to be on. Each later policy table joins a profile through a
  registered `ProfileContributor`, so the profile screens and bundles need no per-table code. Profiles, targets and
  exemptions travel in the organisation bundle; a project's choices in the project bundle (project configuration,
  copied to a project made from a template).
- `default_enabled=False`: an organisation opts in; a fresh install is switched on through the server default table.
- The engine seams live in core `services/` with each type's current behaviour as the default; this module only
  registers resolvers, checks and adapters on top (`modules.seams`), so core never imports it.

Dependencies: `modules.registry`, `modules.seams`.
"""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import OrgRole, ProjectRole
from app.modules.registry import (
    ModuleDefinition,
    ModuleFrontendManifest,
    ModuleOrgBundleHooks,
    ModuleProjectBundleHooks,
    ModuleRoleDefinition,
    ModuleScheduledJob,
    ModuleSubComponentDefinition,
    PerfDatasetGenerator,
    PerfPolicy,
    PrincipalReference,
    RecordCopier,
    SeedHook,
)
from app.modules.seams import (
    BaselineCheckProvider,
    GovernanceSeam,
    ModuleAdministrativePermission,
    PageRead,
    PolicyResolver,
    ProfileContributor,
)
from app.modules.traceability import (
    approval_policy,
    baseline_checks,
    baseline_policy,
    bundle,
    configuration_health,
    configuration_policy,
    definition_control,
    exception_governance,
    exception_perf,
    exception_records,
    exceptions,
    health,
    hold,
    lifecycle_policy,
    link_guard,
    link_review_health,
    link_review_policy,
    matrices,
    perf_policy,
    policy_wording,
    profiles,
    record_expectations,
    record_lists,
    required_groups,
    review_policy,
    rule_fields,
    rule_references,
    rules,
    setup_sections,
    stage_workflow_policy,
    status,
)
from app.modules.traceability._shared import (
    APPROVAL_DEFINITION_KIND,
    APPROVAL_POLICIES,
    APPROVE_TRACEABILITY_EXCEPTIONS,
    BASELINE_DEFINITION_KIND,
    BASELINE_POLICIES,
    CONFIGURATION_DEFINITION_KIND,
    CROSS_PROJECT_SETTING_ENTITY_TYPE,
    CROSS_PROJECT_TRACEABILITY,
    DEFINITION_CONTROL_ENTITY_TYPE,
    EXCEPTION_ARTEFACT_TYPE,
    EXCEPTION_CODE_PREFIX,
    GOVERNANCE_HEALTH,
    GOVERNANCE_MANAGER_ROLE,
    GOVERNANCE_ORG_MANAGER_ROLE,
    LIFECYCLE_POLICIES,
    LINK_REVIEW_DEFINITION_KIND,
    MANAGE_ORG_GOVERNANCE,
    MANAGE_ORG_TRACEABILITY,
    MANAGE_PROJECT_GOVERNANCE,
    MANAGE_PROJECT_TRACEABILITY,
    MATRIX_DEFINITION_KIND,
    REQUIRED_GROUPS,
    REVIEW_DEFINITION_KIND,
    REVIEW_POLICIES,
    RULE_DEFINITION_KIND,
    TRACEABILITY_EXCEPTIONS,
    TRACEABILITY_MANAGER_ROLE,
    TRACEABILITY_MATRICES,
    TRACEABILITY_MODULE_KEY,
    TRACEABILITY_ORG_MANAGER_ROLE,
    TRACEABILITY_RULES,
)
from app.modules.traceability.configuration import CONFIGURATION_SECTIONS
from app.modules.traceability.interface_declarations import INTERFACE_GAPS, NO_SCREEN
from app.modules.traceability.mcp_families import MCP_KEPT_TYPED, MCP_SETTINGS, MCP_VOCABULARIES
from app.modules.traceability.mcp_record_types import MCP_RECORD_TYPES
from app.modules.traceability.mcp_tools import build_mcp_tools
from app.modules.traceability.models import (
    GovernanceReviewPolicy,
    TraceabilityException,
)
from app.modules.traceability.reports_definitions import REPORT_DEFINITIONS
from app.services.project_definitions import LIFECYCLE_KIND, STAGE_WORKFLOW_KIND

# Hand-written agent usage guidance, embedded in the MCP skill (see ModuleDefinition.mcp_guidance).
_MCP_GUIDANCE = (Path(__file__).parent / "mcp_guidance.md").read_text(encoding="utf-8")


def get_router() -> APIRouter | None:
    """The module's organisation-scoped router (governance profiles). Imported inside the function so the module's
    own registration cannot form an import cycle."""
    from app.modules.traceability.router import router

    return router


def get_project_router() -> APIRouter | None:
    """The module's project-scoped router (a project's view of the profiles that reach it and its choices), imported
    lazily for the same reason as `get_router`."""
    from app.modules.traceability.project_router import router

    return router


def resolve_file_owner_project_id(db: Session, file_id: UUID) -> UUID | None:
    """`ModuleDefinition.resolve_file_owner_project_id`: the project of the exception a file is evidence of, directly or
    through a comment."""
    from app.modules.traceability.exception_views import ATTACHMENTS
    from app.services.module_attachments import resolve_file_project_id

    return resolve_file_project_id(db, ATTACHMENTS, TraceabilityException, file_id)


def _subtype_in_use(db: Session, artefact_type: str, organization_id: UUID, project_id: UUID | None, name: str) -> str | None:
    """Why a kind of record cannot be renamed or removed: an approval policy or a required field is limited to it, or a
    project must offer it.

    Returns:
        The reasons joined, or `None` when nothing names the kind.
    """
    reasons = (
        approval_policy.subtype_in_use_message(db, artefact_type, organization_id, project_id, name),
        baseline_policy.subtype_in_use_message(db, artefact_type, organization_id, project_id, name),
        configuration_policy.type_lock_message(db, artefact_type, organization_id, project_id, name),
    )
    return " ".join(r for r in reasons if r) or None


def _org_group_block(db: Session, group_id: UUID) -> str | None:
    """Why an organisation group cannot be deleted: an approval policy or a condition of a traceability rule names it."""
    return approval_policy.org_group_block_message(db, group_id) or rule_references.group_block_message(db, group_id)


def _project_group_block(db: Session, group_id: UUID) -> str | None:
    """Why a project group cannot be deleted, as `_org_group_block`."""
    return approval_policy.project_group_block_message(db, group_id) or rule_references.group_block_message(db, group_id)


def _artefact_ids_in_organization(db: Session, organization_id: UUID) -> set[UUID]:
    """`ModuleDefinition.artefact_ids_in_organization`: every exception in the organisation's projects."""
    from app.models.project import Project

    project_ids = select(Project.id).where(Project.organization_id == organization_id)
    return set(db.scalars(select(TraceabilityException.id).where(TraceabilityException.project_id.in_(project_ids))))


_PROJECT_ROUTES = "/api/v1/projects/{project_id}/modules/traceability"

MODULE_DEFINITION = ModuleDefinition(
    key=TRACEABILITY_MODULE_KEY,
    no_screen=NO_SCREEN,
    interface_gaps=INTERFACE_GAPS,
    name="Traceability & Governance",
    description=(
        "Governance: lifecycle, approval, review and baseline policy per record type, set by the organisation as "
        "profiles that can be enforced, defaulted or opted into, with a health view. Traceability: rules for "
        "which links a record must carry, with status, exceptions, cross-project reach and matrices."
    ),
    version="0.1.0",
    default_enabled=False,
    implemented=True,
    get_router=get_router,
    get_project_router=get_project_router,
    models_import_path="app.modules.traceability.models",
    migrations_dir="app/modules/traceability/migrations",
    org_bundle_hooks=ModuleOrgBundleHooks(
        export=bundle.export_org_data, import_=bundle.import_org_data,
        export_with_projects=bundle.export_org_project_data, import_with_projects=bundle.import_org_project_data,
    ),
    project_bundle_hooks=ModuleProjectBundleHooks(
        export=bundle.export_project_data, import_=bundle.import_project_data, import_late=bundle.import_late_project_data,
        template_record_keys=frozenset({bundle.EXCEPTIONS_KEY}), template_reset=bundle.reset_for_template,
        template_configuration_keys=frozenset({
            bundle.CHOICES_KEY, bundle.OWN_PROFILES_KEY, bundle.APPROVAL_POLICIES_KEY, bundle.REVIEW_POLICIES_KEY,
            bundle.LINK_REVIEW_POLICIES_KEY, bundle.CONFIGURATION_REQUIREMENTS_KEY, bundle.BASELINE_POLICY_KEY,
            bundle.HEALTH_SETTINGS_KEY, bundle.RULES_KEY, bundle.HIDDEN_RULES_KEY, bundle.MATRICES_KEY,
            bundle.HIDDEN_MATRICES_KEY,
        }),
        template_excluded={
            bundle.HEALTH_RUNNER_KEY: (
                "A named person who runs the baseline checks is not copied: they must hold a role in the project that is "
                "made from the template, which names its own."
            ),
        },
    ),
    frontend_manifest=ModuleFrontendManifest(
        tier="installed",
        nav_label="Traceability",
        nav_path=f"/projects/{{project_id}}/modules/{TRACEABILITY_MODULE_KEY}/overview",
        nav_icon="waypoints",
        nav_sub_components_any=(TRACEABILITY_RULES, TRACEABILITY_MATRICES, TRACEABILITY_EXCEPTIONS),
    ),
    sub_components=(
        ModuleSubComponentDefinition(key=LIFECYCLE_POLICIES, name="Lifecycle policies"),
        ModuleSubComponentDefinition(key=APPROVAL_POLICIES, name="Approval policies"),
        ModuleSubComponentDefinition(key=REVIEW_POLICIES, name="Review policies"),
        ModuleSubComponentDefinition(key=BASELINE_POLICIES, name="Baseline policies"),
        ModuleSubComponentDefinition(key=GOVERNANCE_HEALTH, name="Governance health"),
        ModuleSubComponentDefinition(key=REQUIRED_GROUPS, name="Required groups"),
        ModuleSubComponentDefinition(key=TRACEABILITY_RULES, name="Traceability rules"),
        ModuleSubComponentDefinition(
            key=TRACEABILITY_EXCEPTIONS, name="Traceability exceptions", requires=(TRACEABILITY_RULES,),
            artefact_types=(EXCEPTION_ARTEFACT_TYPE,),
        ),
        ModuleSubComponentDefinition(key=TRACEABILITY_MATRICES, name="Traceability matrices"),
        ModuleSubComponentDefinition(
            key=CROSS_PROJECT_TRACEABILITY, name="Cross-project traceability", requires=(TRACEABILITY_RULES,),
        ),
    ),
    policy_resolvers=(
        PolicyResolver(
            seam=GovernanceSeam.LIFECYCLE, resolve_project=lifecycle_policy.resolve_project_policy,
            sub_component=LIFECYCLE_POLICIES,
        ),
        PolicyResolver(
            seam=GovernanceSeam.APPROVAL, resolve=approval_policy.resolve_policy, sub_component=APPROVAL_POLICIES,
        ),
        PolicyResolver(seam=GovernanceSeam.REVIEW, resolve=review_policy.resolve_policy, sub_component=REVIEW_POLICIES),
        PolicyResolver(
            seam=GovernanceSeam.LINK_REVIEW, resolve_project=link_review_policy.resolve_project_policy,
            sub_component=REVIEW_POLICIES,
        ),
        PolicyResolver(
            seam=GovernanceSeam.LINK, resolve_project=link_guard.resolve_project_policy, sub_component=TRACEABILITY_RULES,
            may_apply=link_guard.may_apply,
        ),
        PolicyResolver(
            seam=GovernanceSeam.CONFIGURATION_REQUIREMENTS, resolve_project=configuration_policy.resolve_project_policy,
        ),
        PolicyResolver(
            seam=GovernanceSeam.STAGE_WORKFLOW, resolve_project=stage_workflow_policy.resolve_project_policy,
            sub_component=LIFECYCLE_POLICIES,
        ),
        PolicyResolver(
            seam=GovernanceSeam.BASELINE, resolve_project=baseline_policy.resolve_project_policy, sub_component=BASELINE_POLICIES,
            may_apply=baseline_policy.may_apply,
        ),
        PolicyResolver(seam=GovernanceSeam.PROJECT_DEFINITION, resolve_project=definition_control.resolve_policy),
    ),
    definition_kinds=definition_control.DEFINITION_KINDS,
    setup_file=setup_sections.SETUP_FILE,
    baseline_check_providers=(
        BaselineCheckProvider(
            key=baseline_checks.REQUIRED_FIELDS_KEY, name="Required fields", artefact_types=(),
            check=baseline_checks.check_required_fields, sub_component=BASELINE_POLICIES, at_moves=True,
        ),
        BaselineCheckProvider(
            key=baseline_checks.REQUIRED_APPROVALS_KEY, name="Required approvals",
            artefact_types=(), check=baseline_checks.check_required_approvals,
            sub_component=BASELINE_POLICIES,
        ),
        BaselineCheckProvider(
            key=baseline_checks.LINKS_REVIEWED_KEY, name="Links to review", artefact_types=(),
            check=baseline_checks.check_links_reviewed, sub_component=REVIEW_POLICIES, at_moves=True,
        ),
        BaselineCheckProvider(
            key=status.RULES_CHECK_KEY, name="Traceability rules", artefact_types=(),
            check=baseline_checks.check_traceability_rules, sub_component=TRACEABILITY_RULES, at_moves=True,
            runs_at_moves=baseline_checks.rules_check_moves,
        ),
    ),
    record_expectation_providers=record_expectations.PROVIDERS,
    managed_group_providers=(required_groups.PROVIDER,),
    validate_org_group_deletion=_org_group_block,
    validate_project_group_deletion=_project_group_block,
    validate_subtype_removal=_subtype_in_use,
    validate_subtype_disabling=configuration_policy.type_lock_message,
    hold_provider=hold.PROVIDER,
    module_demands=(configuration_policy.DEMANDS,),
    profile_contributors=(
        ProfileContributor(
            key=REQUIRED_GROUPS, name="Required groups", count_rows=required_groups.count_rows,
            export_rows=required_groups.export_rows, import_rows=required_groups.import_rows, sub_component=REQUIRED_GROUPS,
            row_key=required_groups.row_key, remove_rows=required_groups.remove_rows,
            tables=('governance_required_groups',),
            describe_row=policy_wording.describe_required_group,
        ),
        ProfileContributor(
            key="lifecycle", name="Lifecycle policy", count_rows=lifecycle_policy.count_rows,
            export_rows=lifecycle_policy.export_rows, import_rows=lifecycle_policy.import_rows,
            sub_component=LIFECYCLE_POLICIES, row_key=lifecycle_policy.row_key, definition_kind=LIFECYCLE_KIND,
            remove_rows=lifecycle_policy.remove_rows,
            tables=('governance_lifecycle_requirements', 'governance_lifecycle_skip_policies', 'governance_stale_policies'),
            describe_row=policy_wording.describe_lifecycle,
        ),
        ProfileContributor(
            key="stage_workflow", name="Stage workflow policy", count_rows=stage_workflow_policy.count_rows,
            export_rows=stage_workflow_policy.export_rows, import_rows=stage_workflow_policy.import_rows,
            sub_component=LIFECYCLE_POLICIES, row_key=stage_workflow_policy.row_key, definition_kind=STAGE_WORKFLOW_KIND,
            remove_rows=stage_workflow_policy.remove_rows,
            tables=('governance_stage_workflow_policies',),
            describe_row=policy_wording.describe_stage_workflow,
        ),
        ProfileContributor(
            key="approval", name="Approval policy", count_rows=approval_policy.count_rows,
            export_rows=approval_policy.export_rows, import_rows=approval_policy.import_rows,
            sub_component=APPROVAL_POLICIES, row_key=approval_policy.row_key, definition_kind=APPROVAL_DEFINITION_KIND,
            export_project=approval_policy.export_project, import_project=approval_policy.import_project,
            remove_rows=approval_policy.remove_rows, remove_project=approval_policy.remove_project,
            tables=('governance_approval_policies',),
            describe_row=policy_wording.describe_approval,
        ),
        ProfileContributor(
            key="review", name="Review policy", count_rows=review_policy.count_rows,
            export_rows=review_policy.export_rows, import_rows=review_policy.import_rows, sub_component=REVIEW_POLICIES,
            audit_rows=review_policy.audit_rows, row_key=review_policy.row_key, definition_kind=REVIEW_DEFINITION_KIND,
            export_project=review_policy.export_project, import_project=review_policy.import_project_rows,
            remove_rows=review_policy.remove_rows, remove_project=review_policy.remove_project,
            tables=('governance_review_policies',),
            describe_row=policy_wording.describe_review,
        ),
        ProfileContributor(
            key="link_review", name="Link review policy", count_rows=link_review_policy.count_rows,
            export_rows=link_review_policy.export_rows, import_rows=link_review_policy.import_rows,
            sub_component=REVIEW_POLICIES, row_key=link_review_policy.row_key, definition_kind=LINK_REVIEW_DEFINITION_KIND,
            export_project=link_review_policy.export_project, import_project=link_review_policy.import_project_rows,
            remove_rows=link_review_policy.remove_rows, remove_project=link_review_policy.remove_project,
            tables=('governance_link_review_policies',),
            describe_row=policy_wording.describe_link_review,
        ),
        ProfileContributor(
            key="configuration_requirements", name="Configuration requirements", count_rows=configuration_policy.count_rows,
            export_rows=configuration_policy.export_rows, import_rows=configuration_policy.import_rows,
            sub_component=BASELINE_POLICIES, row_key=configuration_policy.row_key,
            definition_kind=CONFIGURATION_DEFINITION_KIND, export_project=configuration_policy.export_project,
            import_project=configuration_policy.import_project_rows, remove_rows=configuration_policy.remove_rows,
            remove_project=configuration_policy.remove_project,
            tables=('governance_configuration_requirements',),
            describe_row=policy_wording.describe_configuration,
        ),
        ProfileContributor(
            key="traceability_rules", name="Traceability rules", count_rows=rules.count_rows,
            export_rows=rules.export_rows, import_rows=rules.import_rows, sub_component=TRACEABILITY_RULES,
            row_key=rules.row_key, definition_kind=RULE_DEFINITION_KIND, org_permission=MANAGE_ORG_TRACEABILITY,
            project_permission=MANAGE_PROJECT_TRACEABILITY,
            export_project=rules.export_project, import_project=rules.import_project_rows,
            remove_rows=rules.remove_rows, remove_project=rules.remove_project,
            tables=('governance_traceability_rules',),
            describe_row=policy_wording.describe_rule,
        ),
        ProfileContributor(
            key="traceability_matrices", name="Traceability matrices", count_rows=matrices.count_rows,
            export_rows=matrices.export_rows, import_rows=matrices.import_rows, sub_component=TRACEABILITY_MATRICES,
            row_key=matrices.row_key, definition_kind=MATRIX_DEFINITION_KIND, org_permission=MANAGE_ORG_TRACEABILITY,
            project_permission=MANAGE_PROJECT_TRACEABILITY,
            export_project=matrices.export_project, import_project=matrices.import_project_rows,
            remove_rows=matrices.remove_rows, remove_project=matrices.remove_project,
            tables=('governance_traceability_matrices',),
            describe_row=policy_wording.describe_matrix,
        ),
        ProfileContributor(
            key="baseline", name="Baseline policy", count_rows=baseline_policy.count_rows,
            export_rows=baseline_policy.export_rows, import_rows=baseline_policy.import_rows, sub_component=BASELINE_POLICIES,
            row_key=baseline_policy.row_key, definition_kind=BASELINE_DEFINITION_KIND,
            export_project=baseline_policy.export_project, import_project=baseline_policy.import_project,
            remove_rows=baseline_policy.remove_rows, remove_project=baseline_policy.remove_project,
            tables=('governance_baseline_policies',),
            describe_row=policy_wording.describe_baseline,
        ),
    ),
    profile_tables_not_in_file={
        "governance_profile_targets": "The file's own `targets` section carries the reach, by project code.",
        "governance_profile_exemptions": "The file's own `exemptions` section carries the exemptions, by project code.",
        "governance_profile_choices": "A choice is a project's own decision about a profile; the setup file and the project bundle carry it.",
    },
    artefact_types=(EXCEPTION_ARTEFACT_TYPE,),
    artefact_type_labels={EXCEPTION_ARTEFACT_TYPE: "Traceability exception"},
    not_linkable={
        EXCEPTION_ARTEFACT_TYPE: (
            "An exception names the one record and rule it is about in its own fields; links would suggest a second way "
            "to say what it covers."
        ),
    },
    default_code_prefixes={EXCEPTION_ARTEFACT_TYPE: EXCEPTION_CODE_PREFIX},
    artefact_ids_in_organization=_artefact_ids_in_organization,
    resolve_file_owner_project_id=resolve_file_owner_project_id,
    artefact_summary_providers=exception_records.SUMMARY_PROVIDERS,
    search_providers=exception_records.SEARCH_PROVIDERS,
    report_fields=exception_records.REPORT_FIELDS,
    record_attachments=exception_records.RECORD_ATTACHMENTS,
    markdown_fields=exception_records.MARKDOWN_FIELDS,
    record_tables=exception_records.RECORD_TABLES,
    record_copiers={EXCEPTION_ARTEFACT_TYPE: RecordCopier(target="record")},
    scaling_probes=exception_records.SCALING_PROBES,
    seed_hooks=(
        SeedHook("demo", "records", "app.modules.traceability.seed_demo:seed_records", 20),
        SeedHook("demo", "links", "app.modules.traceability.seed_demo:seed_links", 20),
        SeedHook("demo", "finish", "app.modules.traceability.seed_demo:seed_finish", 20),
        SeedHook("demo", "summary", "app.modules.traceability.seed_demo:seed_summary", 20),
    ),
    perf_generators={
        EXCEPTION_ARTEFACT_TYPE: PerfDatasetGenerator(generate=exception_perf.generate_exceptions, order=140),
    },
    perf_policy=PerfPolicy(prepare=perf_policy.prepare, apply=perf_policy.apply),
    lifecycles=exception_governance.LIFECYCLES,
    no_record_rights={
        EXCEPTION_ARTEFACT_TYPE: "Its page reads what the person may do from the exception's own response.",
    },
    approved_change={"traceability_exception": "in_place"},
    review_adapters=exception_governance.REVIEW_ADAPTERS,
    health_providers=(*exception_governance.HEALTH_PROVIDERS, link_review_health.PROVIDER, configuration_health.PROVIDER),
    notification_types=(*exceptions.NOTIFICATION_TYPES, *profiles.NOTIFICATION_TYPES),
    rule_condition_fields=rule_fields.FIELDS,
    stage_workflow_references=stage_workflow_policy.references,
    principal_references=(
        PrincipalReference(
            model=GovernanceReviewPolicy, field="default_owner", label="governance review policy default owners",
            audit_entity_type=review_policy.PROJECT_AUDIT_ENTITY_TYPE,
        ),
        PrincipalReference(
            model=TraceabilityException, field="requester", label="traceability exception requesters",
            audit_entity_type=EXCEPTION_ARTEFACT_TYPE, mandatory=True,
        ),
        PrincipalReference(
            model=TraceabilityException, field="approver", label="traceability exception approvers",
            audit_entity_type=EXCEPTION_ARTEFACT_TYPE,
        ),
    ),
    activity_metadata_types={
        "governance_profile": "structure", "governance_approval_policy": "structure", "governance_review_policy": "structure",
        "governance_link_review_policy": "structure", "governance_configuration_requirement": "structure",
        "governance_baseline_policy": "structure", "governance_traceability_rule": "structure", "governance_health_settings": "structure",
        "governance_health_default": "structure", "governance_health": "structure",
        CROSS_PROJECT_SETTING_ENTITY_TYPE: "structure", matrices.MATRIX_AUDIT_ENTITY_TYPE: "structure",
        DEFINITION_CONTROL_ENTITY_TYPE: "structure",
    },
    record_list_filters=(record_lists.ORPHAN_FILTER,),
    record_page_reads=(
        PageRead(f"{_PROJECT_ROUTES}/status/{{artefact_type}}/{{record_id}}"),
        PageRead(f"{_PROJECT_ROUTES}/exceptions", query="include_archived=true&record_id={record_id}"),
    ),
    record_column_contributors=(record_lists.LINK_COLUMNS,),
    scheduled_jobs=(ModuleScheduledJob(job_id="health_snapshots", hour=None, minute=7, run=health.run_scheduled_refresh),),
    mcp_tools=build_mcp_tools(),
    reports=REPORT_DEFINITIONS,
    mcp_guidance=_MCP_GUIDANCE,
    mcp_record_types=MCP_RECORD_TYPES,
    mcp_settings=MCP_SETTINGS,
    mcp_vocabularies=MCP_VOCABULARIES,
    mcp_kept_typed=MCP_KEPT_TYPED,
    mcp_retire_report_tools=True,
    configuration_sections=CONFIGURATION_SECTIONS,
    mcp_id_sources={
        "artefact_id": "get_record_by_code",
        "rule_id": "list_traceability_rules",
        "set_profile_stage_workflow_policy.workflow_id": "get_profile_stage_workflow_policy",
    },
    administrative_permissions=(
        ModuleAdministrativePermission(
            key=MANAGE_ORG_GOVERNANCE, label="Manage organisation governance",
        ),
        ModuleAdministrativePermission(
            key=MANAGE_PROJECT_GOVERNANCE, label="Manage project governance",
            project_roles=(ProjectRole.PROJECT_ADMINISTRATOR, ProjectRole.PROJECT_MANAGER),
        ),
        ModuleAdministrativePermission(
            key=MANAGE_ORG_TRACEABILITY, label="Manage organisation traceability",
        ),
        ModuleAdministrativePermission(
            key=MANAGE_PROJECT_TRACEABILITY, label="Manage project traceability",
            project_roles=(ProjectRole.PROJECT_ADMINISTRATOR, ProjectRole.PROJECT_MANAGER),
        ),
        ModuleAdministrativePermission(
            key=APPROVE_TRACEABILITY_EXCEPTIONS, label="Approve traceability exceptions",
            org_roles=(OrgRole.ORG_ADMIN,), project_roles=(ProjectRole.PROJECT_MANAGER,),
        ),
    ),
    roles=(
        ModuleRoleDefinition(
            role_key=GOVERNANCE_MANAGER_ROLE, name="Governance Manager",
            description=(
                "Manages the project's lifecycle, approval, review and baseline policy, its profile choices and its "
                "health view. Editing the approval policy can make the holder an approver."
            ),
            scope="project", permissions=(MANAGE_PROJECT_GOVERNANCE,),
        ),
        ModuleRoleDefinition(
            role_key=GOVERNANCE_ORG_MANAGER_ROLE, name="Organisation Governance Manager",
            description=(
                "Manages the organisation's governance profiles and policy, and the governance policy of every project. "
                "Editing an approval policy can make the holder an approver, and requiring a group in projects can give "
                "the holder access to them unless the organisation requires the right to grant a group's roles."
            ),
            scope="org", permissions=(MANAGE_ORG_GOVERNANCE, MANAGE_PROJECT_GOVERNANCE),
        ),
        ModuleRoleDefinition(
            role_key=TRACEABILITY_MANAGER_ROLE, name="Traceability Manager",
            description="Manages the project's traceability rules, enforcement levels and matrices.",
            scope="project", permissions=(MANAGE_PROJECT_TRACEABILITY,),
        ),
        ModuleRoleDefinition(
            role_key=TRACEABILITY_ORG_MANAGER_ROLE, name="Organisation Traceability Manager",
            description=(
                "Manages the organisation's rules and matrix definitions, and the traceability "
                "configuration of every project."
            ),
            scope="org", permissions=(MANAGE_ORG_TRACEABILITY, MANAGE_PROJECT_TRACEABILITY),
        ),
    ),
)
