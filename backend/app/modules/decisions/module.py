"""
Module: modules.decisions.module

Registers Decision Management through `MODULE_DEFINITION`: its two sub-components (Decisions and Options comparisons,
each usable alone; a comparison marks the scores that rest on a record when it changes), the module roles of each with
the setting that lets the Decision roles also carry the comparison roles (`role_links`), org and project routers, file-owner
resolution, the nav entry, four reports and subtype providers (rights per
Decision type and comparison type). The default Decision and comparison types are seeded for each new organisation (a project hides, renames, reorders
or adds to them); the ADR packs are an org-creation choice. MCP: read tools plus `approve_decision`/
`reject_decision` and the comparison tools, gated by `require_ai_approvals_enabled`. `default_enabled` is `False`.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter
from sqlalchemy.orm import Session

from app.models.project import Project
from app.modules.decisions import activity_links as _activity_links
from app.modules.decisions import export as bundle_export
from app.modules.decisions.comparisons.advisories import APPROVAL_ADVISORIES
from app.modules.decisions.comparisons.baseline_snapshot import COMPARISON_SNAPSHOTS
from app.modules.decisions.comparisons.configuration_settings import CONFIGURATION_SETTINGS
from app.modules.decisions.comparisons.copying import copy_comparison_parts
from app.modules.decisions.comparisons.mcp_tools import COMPARISON_TOOLS
from app.modules.decisions.comparisons.models import ComparisonEvaluator, OptionsComparison
from app.modules.decisions.comparisons.perf_dataset import generate_comparisons
from app.modules.decisions.comparisons.references import forget_record
from app.modules.decisions.comparisons.scoring import artefact_dependents, on_artefact_changed
from app.modules.decisions.comparisons.service import (
    COMPARISON_CODE_PREFIX,
    comparison_record_subtypes,
    comparison_subtype_options,
    list_type_names_for_organization,
)
from app.modules.decisions.comparisons.submissions import evaluators_at_work
from app.modules.decisions.comparisons.summaries import COMPARISON_SUMMARIES, comparison_ids_in_organization
from app.modules.decisions.configuration import CONFIGURATION_SECTIONS
from app.modules.decisions.health import HEALTH_PROVIDERS
from app.modules.decisions.interface_declarations import INTERFACE_GAPS, NO_SCREEN
from app.modules.decisions.lifecycles import LIFECYCLES
from app.modules.decisions.long_text import MARKDOWN_FIELDS, PLAIN_TEXT_FIELDS
from app.modules.decisions.mcp_families import MCP_PARTS, MCP_VOCABULARIES
from app.modules.decisions.mcp_record_types import MCP_RECORD_TYPES
from app.modules.decisions.mcp_tools import AUTHORING_TOOLS
from app.modules.decisions.models import Decision
from app.modules.decisions.perf_dataset import generate_decisions
from app.modules.decisions.record_attachments import NO_RECORD_ATTACHMENTS, RECORD_ATTACHMENTS
from app.modules.decisions.record_tables import RECORD_TABLES
from app.modules.decisions.report_fields import REPORT_FIELDS
from app.modules.decisions.report_starters import REPORT_STARTER_SECTIONS
from app.modules.decisions.reports import REPORT_DEFINITIONS
from app.modules.decisions.rights import RECORD_RIGHTS
from app.modules.decisions.scaling_probes import SCALING_PROBES
from app.modules.decisions.search import SEARCH_PROVIDERS
from app.modules.decisions.service import (
    COMPARISON_APPROVE_PERMISSION,
    COMPARISON_ARTEFACT_TYPE,
    COMPARISON_LEAD_ROLE,
    COMPARISON_LINK_PERMISSION,
    COMPARISON_MANAGE_PERMISSION,
    COMPARISON_SUBCOMPONENT_KEY,
    DECISION_APPROVE_PERMISSION,
    DECISION_ARTEFACT_TYPE,
    DECISION_CODE_PREFIX,
    DECISION_LINK_PERMISSION,
    DECISION_SUBCOMPONENT_KEY,
    DECISION_TEMPLATE_PACKS,
    DECISIONS_MODULE_KEY,
    LINK_TYPE_SEEDS,
)
from app.modules.registry import (
    ArtefactSummary,
    ArtefactSummaryProvider,
    BrowseLevel,
    McpToolDefinition,
    ModuleDefinition,
    ModuleFrontendManifest,
    ModuleNavEntry,
    ModuleOrgBundleHooks,
    ModuleProjectBundleHooks,
    ModuleRoleDefinition,
    ModuleRoleLinkDefinition,
    ModuleSubComponentDefinition,
    NavGroup,
    OrgCreationChoiceOption,
    PerfDatasetGenerator,
    PrincipalReference,
    RecordCommentProvider,
    RecordCopier,
    SeedHook,
    with_mcp_parts,
)
from app.modules.seams import ReviewDateSchedule
from app.services.ended_filter import live_flat
from app.services.report_framework import report_mcp_tools

_ROUTER_PREFIX = f"/api/v1/orgs/{{organization_id}}/modules/{DECISIONS_MODULE_KEY}"
_PROJECT_ROUTER_PREFIX = f"/api/v1/projects/{{project_id}}/modules/{DECISIONS_MODULE_KEY}"


def get_router() -> APIRouter | None:
    """This module's org-scoped `APIRouter` (Decision Template
    CRUD). Imported inside the function body, not at module top-level, to
    avoid any import-cycle risk with this module's own registration (see
    this module's own docstring)."""
    from app.modules.decisions.router import router as decisions_router

    return decisions_router


def get_project_router() -> APIRouter | None:
    """This module's project-scoped `APIRouter` (Decision CRUD,
    lifecycle transitions, relationships, comments, files, Decision Type
    management). Imported inside the function body for the same import-
    cycle reason as `get_router()`."""
    from app.modules.decisions.project_router import router as decisions_project_router

    return decisions_project_router


def resolve_file_owner_project_id(db: Session, file_id: UUID) -> UUID | None:
    """This module's `ModuleDefinition.resolve_file_owner_project_id` hook
 — imported lazily for the same import-cycle reason as
    `get_router()`."""
    from app.modules.decisions.service import resolve_decision_file_project_id

    return resolve_decision_file_project_id(db, file_id)


def _decision_subtypes(db: Session, organization_id: uuid.UUID) -> list[str]:
    """This module's `ModuleDefinition.subtype_providers[DECISION_ARTEFACT_
    TYPE]` hook — Fine-Grained Access Control's "real consumer on day one". Imported lazily for the same import-
    cycle reason as this module's other hook functions."""
    from app.modules.decisions.service import list_decision_type_names_for_organization

    return list_decision_type_names_for_organization(db, organization_id)


def _decision_record_subtypes(db: Session, project_id: uuid.UUID, record_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, str]:
    """This module's `ModuleDefinition.record_subtypes[DECISION_ARTEFACT_TYPE]` hook (imported lazily, as the others)."""
    from app.modules.decisions.service import decision_record_subtypes

    return decision_record_subtypes(db, project_id, record_ids)


def _decision_subtype_options(db: Session, organization_id: uuid.UUID, project_id: uuid.UUID | None) -> list[str]:
    """This module's `ModuleDefinition.record_subtype_options[DECISION_ARTEFACT_TYPE]` hook."""
    from app.modules.decisions.service import decision_subtype_options

    return decision_subtype_options(db, organization_id, project_id)


def _seed_org_defaults(db: Session, organization_id: UUID) -> None:
    """This module's `ModuleDefinition.on_org_created` hook, imported lazily to avoid an import cycle."""
    from app.modules.decisions.service import seed_org_defaults

    seed_org_defaults(db, organization_id)


def _seed_org_templates(db: Session, organization_id: uuid.UUID, selected_keys: frozenset[str]) -> None:
    """This module's `ModuleDefinition.on_org_created_with_choices` hook.
    Imported lazily for the same import-cycle reason as `_seed_new_project`."""
    from app.modules.decisions.service import seed_decision_templates

    seed_decision_templates(db, organization_id, selected_keys)


_ORG_CREATION_CHOICES = tuple(
    OrgCreationChoiceOption(
        key=pack.choice_key,
        group_label="Decision templates",
        label=pack.name,
        description=pack.description,
        default_selected=True,
    )
    for pack in DECISION_TEMPLATE_PACKS
)


def _artefact_ids_in_organization(db: Session, organization_id: UUID) -> set[UUID]:
    """`ModuleDefinition.artefact_ids_in_organization`: every Decision and options comparison in the
    organisation's projects, for org deletion's polymorphic cleanup."""
    from sqlalchemy import select

    from app.modules.decisions.models import Decision

    return set(db.scalars(
        select(Decision.id).join(Project, Project.id == Decision.project_id)
        .where(Project.organization_id == organization_id)
    ).all()) | comparison_ids_in_organization(db, organization_id)


def _decision_summaries(db: Session, decisions) -> list[ArtefactSummary]:
    """Summaries for `decisions`, resolving each one's decision type name (the finder's
    `decision_type` facet) in one statement."""
    from app.modules.decisions.service import decision_type_names

    names = decision_type_names(db, [d.decision_type_id for d in decisions])
    return [
        ArtefactSummary(
            id=d.id, project_id=d.project_id, label=f"{d.unique_code} {d.title}", status=d.status.value,
            facets={"decision_type": (str(d.decision_type_id), names.get(d.decision_type_id, ""))},
        )
        for d in decisions
    ]


def _get_decision_summary(db: Session, decision_id: UUID) -> ArtefactSummary | None:
    """`ArtefactSummaryProvider.get` for Decisions."""
    from app.modules.decisions.models import Decision

    decision = db.get(Decision, decision_id)
    return None if decision is None else _decision_summaries(db, [decision])[0]


def _get_many_decision_summaries_in_project(
    db: Session, project_id: UUID, decision_ids: Sequence[UUID]
) -> list[ArtefactSummary]:
    """`ArtefactSummaryProvider.get_many_in_project` for Decisions: the given
    decisions that belong to `project_id`, in one query."""
    from sqlalchemy import select

    from app.modules.decisions.models import Decision

    # query-order-ok: the caller keys the summaries by id
    rows = db.scalars(select(Decision).where(Decision.id.in_(decision_ids), Decision.project_id == project_id)).all()
    return _decision_summaries(db, rows)


def _list_decision_summaries(db: Session, project_id: UUID) -> list[ArtefactSummary]:
    """`ArtefactSummaryProvider.list_for_project` for Decisions (unarchived, by code)."""
    from sqlalchemy import select

    from app.modules.decisions.models import Decision

    rows = db.scalars(
        select(Decision).where(Decision.project_id == project_id, live_flat(DECISION_ARTEFACT_TYPE, Decision.status))
        .order_by(Decision.unique_code)
    ).all()
    return _decision_summaries(db, rows)


#: How the History page classifies the changes of a comparison's parts.
_ACTIVITY_ACTION_KINDS = dict.fromkeys(
    (
        "scoring_changed", "criterion_added", "criterion_updated", "criterion_removed", "criteria_reordered", "weights_changed",
        "weight_judgements_changed", "option_added", "options_added", "option_updated", "option_removed", "options_reordered",
        "scores_changed", "option_judgements_changed", "scores_confirmed", "needs_reassessment", "named_record_deleted",
        "evaluators_added", "evaluator_changed", "evaluator_removed", "evaluator_withdrawn", "evaluator_reinstated",
        "evaluator_scores_entered", "scores_submitted", "submission_withdrawn", "scoring_opened", "scoring_reopened",
        "proposals_confirmed", "proposals_discarded", "recommendation_changed", "decision_created",
        "template_applied",
    ),
    "edited",
)

# Hand-written agent usage guidance, embedded in the MCP skill (see ModuleDefinition.mcp_guidance).
_MCP_GUIDANCE = (Path(__file__).parent / "mcp_guidance.md").read_text(encoding="utf-8")


MODULE_DEFINITION = ModuleDefinition(
    key=DECISIONS_MODULE_KEY,
    no_screen=NO_SCREEN,
    interface_gaps=INTERFACE_GAPS,
    name="Decision Management",
    description=(
        "Record, approve, and supersede formal decisions made during a project's lifecycle — architecture, "
        "design, engineering, strategy, and operational."
    ),
    version="0.1.0",
    default_enabled=False,
    implemented=True,
    get_router=get_router,
    get_project_router=get_project_router,
    resolve_file_owner_project_id=resolve_file_owner_project_id,
    subtype_providers={DECISION_ARTEFACT_TYPE: _decision_subtypes, COMPARISON_ARTEFACT_TYPE: list_type_names_for_organization},
    record_subtypes={DECISION_ARTEFACT_TYPE: _decision_record_subtypes, COMPARISON_ARTEFACT_TYPE: comparison_record_subtypes},
    record_subtype_options={
        DECISION_ARTEFACT_TYPE: _decision_subtype_options, COMPARISON_ARTEFACT_TYPE: comparison_subtype_options,
    },
    models_import_path="app.modules.decisions.models",
    migrations_dir="app/modules/decisions/migrations",
    on_org_created=_seed_org_defaults,
    org_bundle_hooks=ModuleOrgBundleHooks(export=bundle_export.export_org_data, import_=bundle_export.import_org_data),
    project_bundle_hooks=ModuleProjectBundleHooks(
        export=bundle_export.export_project_data, import_=bundle_export.import_project_data,
        template_configuration_keys=frozenset({"decision_types", "comparison_types", "comparison_settings"}),
        template_record_keys=frozenset({"decisions", "decision_links", "comparisons", "comparison_links"}),
        template_reset=bundle_export.reset_for_template,
    ),
    org_creation_choices=_ORG_CREATION_CHOICES,
    on_org_created_with_choices=_seed_org_templates,
    frontend_manifest=ModuleFrontendManifest(
        tier="installed",
        nav_label="Decisions",
        nav_path=f"/projects/{{project_id}}/modules/{DECISIONS_MODULE_KEY}",
        nav_icon="scale",
        nav_sub_component=DECISION_SUBCOMPONENT_KEY,
        nav_group=NavGroup(key="decisions", label="Decisions", order=0),
        additional_nav_entries=(
            ModuleNavEntry(
                nav_label="Options comparisons",
                nav_path=f"/projects/{{project_id}}/modules/{DECISIONS_MODULE_KEY}/comparisons",
                nav_icon="scale",
                sub_component=COMPARISON_SUBCOMPONENT_KEY,
                group=NavGroup(key="decisions", label="Decisions", order=2),
            ),
        ),
    ),
    sub_components=(
        ModuleSubComponentDefinition(key=DECISION_SUBCOMPONENT_KEY, name="Decisions"),
        ModuleSubComponentDefinition(key=COMPARISON_SUBCOMPONENT_KEY, name="Options comparisons"),
    ),
    artefact_types=(DECISION_ARTEFACT_TYPE, COMPARISON_ARTEFACT_TYPE),
    artefact_ids_in_organization=_artefact_ids_in_organization,
    artefact_summary_providers={
        COMPARISON_ARTEFACT_TYPE: COMPARISON_SUMMARIES,
        DECISION_ARTEFACT_TYPE: ArtefactSummaryProvider(
            get=_get_decision_summary, list_for_project=_list_decision_summaries,
            get_many_in_project=_get_many_decision_summaries_in_project,
            browse_levels=(BrowseLevel("decision_type", "Decision type"),),
        ),
    },
    activity_link_ends={_activity_links.LINK_EVENT_TYPE: _activity_links.link_ends},
    search_providers=SEARCH_PROVIDERS,
    review_dates={DECISION_ARTEFACT_TYPE: ReviewDateSchedule(), COMPARISON_ARTEFACT_TYPE: ReviewDateSchedule()},
    markdown_fields=MARKDOWN_FIELDS,
    plain_text_fields=PLAIN_TEXT_FIELDS,
    report_fields=REPORT_FIELDS,
    record_attachments=RECORD_ATTACHMENTS,
    no_record_attachments=NO_RECORD_ATTACHMENTS,
    report_starter_sections=REPORT_STARTER_SECTIONS,
    record_tables=RECORD_TABLES,
    record_copiers={COMPARISON_ARTEFACT_TYPE: RecordCopier(copy_parts=copy_comparison_parts)},
    baseline_snapshots={COMPARISON_ARTEFACT_TYPE: COMPARISON_SNAPSHOTS},
    approval_advisories=APPROVAL_ADVISORIES,
    record_comments={COMPARISON_ARTEFACT_TYPE: RecordCommentProvider()},
    record_rights=RECORD_RIGHTS,
    activity_action_kinds=_ACTIVITY_ACTION_KINDS,
    artefact_dependents=artefact_dependents,
    on_artefact_changed=on_artefact_changed,
    on_record_deleted=forget_record,
    scaling_probes=SCALING_PROBES,
    lifecycles=LIFECYCLES,
    approved_change={DECISION_ARTEFACT_TYPE: "lock_and_supersede", COMPARISON_ARTEFACT_TYPE: "new_version"},
    seed_hooks=(
        SeedHook("demo", "records", "app.modules.decisions.seed_demo:seed_records", 30),
        SeedHook("demo", "links", "app.modules.decisions.seed_demo:seed_links", 30),
        SeedHook("demo", "late_records", "app.modules.decisions.comparisons.seed_demo:seed_comparisons", 95),
        SeedHook("demo", "summary", "app.modules.decisions.seed_demo:seed_summary", 30),
        SeedHook("repo_demo", "prepare", "app.modules.decisions.seed_demo:seed_repo_prepare", 10),
        SeedHook("repo_demo", "records", "app.modules.decisions.seed_demo:seed_repo_records", 10),
    ),
    perf_generators={
        DECISION_ARTEFACT_TYPE: PerfDatasetGenerator(generate=generate_decisions, order=110),
        COMPARISON_ARTEFACT_TYPE: PerfDatasetGenerator(generate=generate_comparisons, order=185),
    },
    default_code_prefixes={DECISION_ARTEFACT_TYPE: DECISION_CODE_PREFIX, COMPARISON_ARTEFACT_TYPE: COMPARISON_CODE_PREFIX},
    artefact_type_labels={DECISION_ARTEFACT_TYPE: "Decision", COMPARISON_ARTEFACT_TYPE: "Options comparison"},
    link_type_seeds=LINK_TYPE_SEEDS,
    roles=(
        ModuleRoleDefinition(
            role_key="decision_owner",
            name="Decision Owner",
            description=(
                "Creates, manages and links Decision records and this project's Decision types — the module's "
                "management-level role."
            ),
            scope="project",
            permissions=(DECISION_LINK_PERMISSION,),
            sub_component=DECISION_SUBCOMPONENT_KEY,
        ),
        ModuleRoleDefinition(
            role_key="decision_approver",
            name="Decision Approver",
            description="May approve, reject and supersede Decisions in this project.",
            scope="project",
            # A holder of this flat module role gets the unscoped
            # `(decision, approve_baseline)` permission via `get_effective_permissions`.
            permissions=(DECISION_APPROVE_PERMISSION,),
            sub_component=DECISION_SUBCOMPONENT_KEY,
        ),
        ModuleRoleDefinition(
            role_key=COMPARISON_LEAD_ROLE,
            name="Comparison Lead",
            description="Creates, edits, links, concludes, abandons and reopens any options comparison in this project.",
            scope="project",
            permissions=(COMPARISON_MANAGE_PERMISSION, COMPARISON_LINK_PERMISSION),
            sub_component=COMPARISON_SUBCOMPONENT_KEY,
        ),
        ModuleRoleDefinition(
            role_key="comparison_approver",
            name="Comparison Approver",
            description="May approve or return a concluded options comparison in this project.",
            scope="project",
            permissions=(COMPARISON_APPROVE_PERMISSION,),
            sub_component=COMPARISON_SUBCOMPONENT_KEY,
        ),
    ),
    role_links=(
        ModuleRoleLinkDefinition(
            key="decision_roles",
            name="Decision roles also apply to options comparisons",
            description=(
                "A Decision Owner is also a Comparison Lead, and a Decision Approver also a Comparison Approver. A "
                "comparison role never gives a right on Decisions."
            ),
            source_module_key=DECISIONS_MODULE_KEY,
            source_label="Decision roles",
            roles=((COMPARISON_LEAD_ROLE, "decision_owner"), ("comparison_approver", "decision_approver")),
        ),
    ),
    # The owner (mandatory) and decision maker (optional) may be a user or a group, so deleting a
    # group is blocked or reassigned while a Decision still names it (services.principals).
    principal_references=(
        PrincipalReference(
            model=Decision, field="owner", label="decision owners", audit_entity_type=DECISION_ARTEFACT_TYPE,
            mandatory=True,
        ),
        PrincipalReference(
            model=Decision, field="decision_maker", label="decision makers", audit_entity_type=DECISION_ARTEFACT_TYPE,
        ),
        PrincipalReference(
            model=OptionsComparison, field="owner", label="options comparison owners",
            audit_entity_type=COMPARISON_ARTEFACT_TYPE, mandatory=True,
        ),
        PrincipalReference(
            model=OptionsComparison, field="moderator", label="options comparison moderators",
            audit_entity_type=COMPARISON_ARTEFACT_TYPE,
        ),
        PrincipalReference(
            model=ComparisonEvaluator, field="evaluator", label="options comparison evaluators",
            audit_entity_type=COMPARISON_ARTEFACT_TYPE, record_id_field="comparison_id", multi_valued=True,
            live_filter=evaluators_at_work,
        ),
    ),
    mcp_guidance=_MCP_GUIDANCE,
    mcp_record_types=with_mcp_parts(MCP_RECORD_TYPES, MCP_PARTS),
    mcp_vocabularies=MCP_VOCABULARIES,
    mcp_retire_report_tools=True,
    configuration_sections=CONFIGURATION_SECTIONS,
    configuration_settings=CONFIGURATION_SETTINGS,
    health_providers=HEALTH_PROVIDERS,
    reports=REPORT_DEFINITIONS,
    mcp_tools=(
        McpToolDefinition(
            name="list_decision_types",
            description=(
                "Lists the Decision types a project can use (e.g. Architecture, Design, Strategy): its organisation's "
                "types, minus those it hides, plus its own. Each entry has `is_enabled`; offer only enabled types."
            ),
            method="GET",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/decision-types",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The project whose Decision types to list."},
            ],
        ),
        McpToolDefinition(
            name="list_decisions",
            description="Lists the Decision records in a project.",
            method="GET",
            path_template=_PROJECT_ROUTER_PREFIX,
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The project whose Decisions to list."},
            ],
        ),
        McpToolDefinition(
            name="get_decision",
            description="Fetches a single Decision record, including its current status and content.",
            method="GET",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/{{decision_id}}",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The project that owns the Decision."},
                {"name": "decision_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The Decision to fetch."},
            ],
        ),
        McpToolDefinition(
            name="list_decision_relationships",
            description=(
                "Lists a Decision's relationship links — supersession, Decision<->Requirement "
                "(Implements/Affects), and Decision<->Decision (Depends on/Supersedes/Conflicts with)."
            ),
            method="GET",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/{{decision_id}}/relationships",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The project that owns the Decision."},
                {"name": "decision_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The Decision whose relationships to list."},
            ],
        ),
        McpToolDefinition(
            name="list_decision_comments",
            description="Lists the comments on a Decision.",
            method="GET",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/{{decision_id}}/comments",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The project that owns the Decision."},
                {"name": "decision_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The Decision whose comments to list."},
            ],
        ),
        McpToolDefinition(
            name="add_decision_comment",
            description="Adds a comment to a Decision's discussion.",
            method="POST",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/{{decision_id}}/comments",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The project that owns the Decision."},
                {"name": "decision_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The Decision to comment on."},
                {"name": "body", "type": "string", "required": True, "in": "body", "description": "The comment text, in Markdown."},
            ],
        ),
        McpToolDefinition(
            name="list_decision_files",
            description="Lists the files directly attached to a Decision (not comment attachments).",
            method="GET",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/{{decision_id}}/files",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The project that owns the Decision."},
                {"name": "decision_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The Decision whose attached files to list."},
            ],
        ),
        McpToolDefinition(
            name="list_decision_templates",
            description=(
                "Lists an organisation's Decision templates (e.g. Nygard/MADR/Y-Statement ADR packs) "
                "available for use when creating a Decision."
            ),
            method="GET",
            path_template=f"{_ROUTER_PREFIX}/templates",
            params=[
                {"name": "organization_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The organisation whose Decision templates to list."},
            ],
        ),
        # Approve/reject reach routes gated by `require_ai_approvals_enabled`;
        # declaring them here does not bypass that gate.
        McpToolDefinition(
            name="approve_decision",
            description=(
                "Formally approves a Decision (moves it from Under Review to Approved). Reached through MCP "
                "only when this project's and its organisation's AI-approval opt-in are both enabled."
            ),
            method="POST",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/{{decision_id}}/approve",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The project that owns the Decision."},
                {"name": "decision_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The Decision to approve."},
                {"name": "comment", "type": "string", "required": False, "in": "body",
                 "description": "Optional comment explaining the approval."},
            ],
        ),
        McpToolDefinition(
            name="reject_decision",
            description=(
                "Formally rejects a Decision (a comment is required). Reached through MCP only when this "
                "project's and its organisation's AI-approval opt-in are both enabled."
            ),
            method="POST",
            path_template=f"{_PROJECT_ROUTER_PREFIX}/{{decision_id}}/reject",
            params=[
                {"name": "project_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The project that owns the Decision."},
                {"name": "decision_id", "type": "uuid", "required": True, "in": "path",
                 "description": "The Decision to reject."},
                {"name": "comment", "type": "string", "required": True, "in": "body",
                 "description": "Comment explaining the rejection; the endpoint 400s if left blank."},
            ],
        ),
    )
    + AUTHORING_TOOLS
    + COMPARISON_TOOLS
    + report_mcp_tools(REPORT_DEFINITIONS, project_router_prefix=_PROJECT_ROUTER_PREFIX),
)
