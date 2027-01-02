"""
Module: modules.risk_management.module

Registers Risk Management through `MODULE_DEFINITION`: roles (`risk_manager`,
`risk_acceptor`, `risk_type_admin`), the `risk` artefact type and scoring scheme,
one sub-component, summaries, link type seeds, notification types, the review
adapter (the core review engine sends the reminders), `on_artefact_changed`, reports, principal references, bundle
hooks, MCP tools and the Tier A frontend manifest. `on_org_created` seeds the
default types. `default_enabled=False`.
"""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import LinkFlow
from app.modules.registry import (
    ArtefactChange,
    LinkTypeSeed,
    ModuleDefinition,
    ModuleFrontendManifest,
    ModuleOrgBundleHooks,
    ModuleProjectBundleHooks,
    ModuleRoleDefinition,
    ModuleSubComponentDefinition,
    PerfDatasetGenerator,
    PrincipalReference,
    RecordRef,
    SeedHook,
    with_mcp_parts,
)
from app.modules.risk_management import export as risk_export
from app.modules.risk_management._shared import RISK_ACCEPT_PERMISSION, RISK_MANAGE_PERMISSION
from app.modules.risk_management.alerts import NOTIFICATION_TYPES
from app.modules.risk_management.configuration import CONFIGURATION_SECTIONS
from app.modules.risk_management.health import HEALTH_PROVIDERS
from app.modules.risk_management.interface_declarations import INTERFACE_GAPS, NO_SCREEN
from app.modules.risk_management.lifecycles import LIFECYCLES
from app.modules.risk_management.long_text import MARKDOWN_FIELDS, PLAIN_TEXT_FIELDS
from app.modules.risk_management.mcp_families import MCP_PARTS, MCP_SETTINGS, MCP_VOCABULARIES
from app.modules.risk_management.mcp_record_types import MCP_RECORD_TYPES
from app.modules.risk_management.mcp_tools import build_mcp_tools
from app.modules.risk_management.models import RiskVersion
from app.modules.risk_management.perf_dataset import generate_risks
from app.modules.risk_management.record_attachments import NO_RECORD_ATTACHMENTS, RECORD_ATTACHMENTS
from app.modules.risk_management.record_tables import RECORD_TABLES
from app.modules.risk_management.report_fields import REPORT_FIELDS
from app.modules.risk_management.report_starters import REPORT_STARTER_SECTIONS
from app.modules.risk_management.reports import REPORT_DEFINITIONS
from app.modules.risk_management.reviews import RISK_REVIEW_ADAPTER
from app.modules.risk_management.rights import RECORD_RIGHTS
from app.modules.risk_management.scaling_probes import SCALING_PROBES
from app.modules.risk_management.scoring import RISK_SCORING_SCHEME
from app.modules.risk_management.search import SEARCH_PROVIDERS
from app.modules.risk_management.service import (
    RISK_ARTEFACT_TYPE,
    RISK_CODE_PREFIX,
    RISK_MODULE_KEY,
    RISK_SUBCOMPONENT_KEY,
    RISK_TYPES,
)
from app.modules.risk_management.summaries import RISK_SUMMARY_PROVIDER
from app.modules.risk_management.treatment import (
    IMPACTS_FORWARD,
    IMPACTS_REVERSE,
    TREATED_BY_FORWARD,
    TREATED_BY_REVERSE,
)

# Hand-written agent usage guidance, embedded in the MCP skill (see ModuleDefinition.mcp_guidance).
_MCP_GUIDANCE = (Path(__file__).parent / "mcp_guidance.md").read_text(encoding="utf-8")

# `design` is a reserved name, listed so the link type accepts it once a module registers it; until then it is not
# offered.
LINK_TYPE_SEEDS: tuple[LinkTypeSeed, ...] = (
    LinkTypeSeed(
        TREATED_BY_FORWARD, TREATED_BY_REVERSE, LinkFlow.NONE,
        allowed_source_types=(RISK_ARTEFACT_TYPE,), allowed_target_types=("requirement_action",),
    ),
    LinkTypeSeed(
        IMPACTS_FORWARD, IMPACTS_REVERSE, LinkFlow.NONE,
        allowed_source_types=(RISK_ARTEFACT_TYPE,), allowed_target_types=("requirement", "design", "architecture_element"),
    ),
    # Merges into Decision Management's "Addresses" (decision -> pain point): a Decision may address a Risk.
    LinkTypeSeed(
        "Addresses", "Is addressed by", LinkFlow.NONE,
        allowed_source_types=("decision",), allowed_target_types=(RISK_ARTEFACT_TYPE,),
    ),
)


def _principal_references() -> tuple[PrincipalReference, ...]:
    """The owner field, which may name a user or a group (`services.principals`). It is optional and lives
    on version rows, so only the current version is counted or reassigned (`live_filter`) and the audit
    event is about the risk (`record_id_field`)."""
    return (
        PrincipalReference(
            model=RiskVersion, field="owner", label="risk owners", audit_entity_type=RISK_ARTEFACT_TYPE,
            live_filter=lambda: RiskVersion.valid_to.is_(None), record_id_field="risk_id",
        ),
    )


def get_router() -> APIRouter | None:
    """The org-scoped router (Risk type vocabulary); imported lazily to avoid
    import cycles with this module's own registration."""
    from app.modules.risk_management.router import router

    return router


def get_project_router() -> APIRouter | None:
    """The project-scoped router (Risk CRUD, types, comments, files); imported
    lazily like `get_router`."""
    from app.modules.risk_management.project_router import router

    return router


def resolve_file_owner_project_id(db: Session, file_id: UUID) -> UUID | None:
    """`ModuleDefinition.resolve_file_owner_project_id`: the project owning a
    file attached to a risk (or its comment), else `None`."""
    from app.modules.risk_management.service import resolve_risk_file_project_id

    return resolve_risk_file_project_id(db, file_id)


def _artefact_dependents(db: Session, refs: set[RecordRef]) -> set[RecordRef]:
    """`ModuleDefinition.artefact_dependents`: the records an effective treatment verdict rests on; imported lazily like
    `get_router`."""
    from app.modules.risk_management.alerts import artefact_dependents

    return artefact_dependents(db, refs)


def _on_artefact_changed(db: Session, change: ArtefactChange) -> None:
    """`ModuleDefinition.on_artefact_changed`: flags treatment verdicts resting on
    the changed artefact for reassessment; imported lazily like `get_router`."""
    from app.modules.risk_management.alerts import on_artefact_changed

    on_artefact_changed(db, change)


def _seed_org_defaults(db: Session, organization_id: UUID) -> None:
    """`ModuleDefinition.on_org_created`: seeds the default Risk types."""
    RISK_TYPES.seed_defaults(db, organization_id)


def _artefact_ids_in_organization(db: Session, organization_id: UUID) -> set[UUID]:
    """`ModuleDefinition.artefact_ids_in_organization`: every risk in the
    organisation's projects, for org deletion's polymorphic cleanup."""
    from app.models.project import Project
    from app.modules.risk_management.models import Risk

    project_ids = select(Project.id).where(Project.organization_id == organization_id)
    return set(db.scalars(select(Risk.id).where(Risk.project_id.in_(project_ids))).all())


MODULE_DEFINITION = ModuleDefinition(
    key=RISK_MODULE_KEY,
    no_screen=NO_SCREEN,
    interface_gaps=INTERFACE_GAPS,
    activity_metadata_types={"project_risk_type": "structure"},
    name="Risk Management",
    description=(
        "Record project Risks — statement, cause, risk event, consequence, owner, treatment strategy and "
        "acceptance criteria — with a configurable, org-shared type vocabulary and a configurable "
        "Likelihood × Consequence (optionally × Detectability) scoring matrix that derives each risk's inherent "
        "and residual rating. Every edit is a new version, so a risk's history is retained."
    ),
    version="0.1.0",
    default_enabled=False,
    implemented=True,
    get_router=get_router,
    get_project_router=get_project_router,
    resolve_file_owner_project_id=resolve_file_owner_project_id,
    on_org_created=_seed_org_defaults,
    models_import_path="app.modules.risk_management.models",
    migrations_dir="app/modules/risk_management/migrations",
    artefact_types=(RISK_ARTEFACT_TYPE,),
    default_code_prefixes={RISK_ARTEFACT_TYPE: RISK_CODE_PREFIX},
    artefact_type_labels={RISK_ARTEFACT_TYPE: "Risk"},
    artefact_ids_in_organization=_artefact_ids_in_organization,
    artefact_summary_providers={RISK_ARTEFACT_TYPE: RISK_SUMMARY_PROVIDER},
    search_providers=SEARCH_PROVIDERS,
    markdown_fields=MARKDOWN_FIELDS,
    plain_text_fields=PLAIN_TEXT_FIELDS,
    report_fields=REPORT_FIELDS,
    record_attachments=RECORD_ATTACHMENTS,
    no_record_attachments=NO_RECORD_ATTACHMENTS,
    report_starter_sections=REPORT_STARTER_SECTIONS,
    record_tables=RECORD_TABLES,
    scaling_probes=SCALING_PROBES,
    lifecycles=LIFECYCLES,
    record_rights=RECORD_RIGHTS,
    approved_change={RISK_ARTEFACT_TYPE: "reassessment"},
    seed_hooks=(
        SeedHook("demo", "records", "app.modules.risk_management.seed_demo:seed_records", 60),
        SeedHook("demo", "links", "app.modules.risk_management.seed_demo:seed_links", 60),
        SeedHook("demo", "decorations", "app.modules.risk_management.seed_demo:seed_decorations", 60),
        SeedHook("demo", "summary", "app.modules.risk_management.seed_demo:seed_summary", 60),
        SeedHook("repo_demo", "prepare", "app.modules.risk_management.seed_demo:seed_repo_prepare", 30),
        SeedHook("repo_demo", "records", "app.modules.risk_management.seed_demo:seed_repo_records", 30),
    ),
    perf_generators={RISK_ARTEFACT_TYPE: PerfDatasetGenerator(generate=generate_risks, order=100)},
    link_type_seeds=LINK_TYPE_SEEDS,
    sub_components=(ModuleSubComponentDefinition(key=RISK_SUBCOMPONENT_KEY, name="Risks", default_enabled=True),),
    frontend_manifest=ModuleFrontendManifest(
        tier="installed",
        nav_label="Risks",
        nav_path=f"/projects/{{project_id}}/modules/{RISK_MODULE_KEY}/risks",
        nav_icon="shield-alert",
        nav_sub_component=RISK_SUBCOMPONENT_KEY,
    ),
    scoring_schemes=(RISK_SCORING_SCHEME,),
    reports=REPORT_DEFINITIONS,
    org_bundle_hooks=ModuleOrgBundleHooks(export=risk_export.export_org_data, import_=risk_export.import_org_data),
    project_bundle_hooks=ModuleProjectBundleHooks(
        export=risk_export.export_project_data, import_=risk_export.import_project_data,
        template_configuration_keys=frozenset({"risk_project_types", "risk_hidden_org_types"}),
        template_record_keys=frozenset({"risks"}),
        template_reset=risk_export.reset_for_template,
    ),
    notification_types=NOTIFICATION_TYPES,
    on_artefact_changed=_on_artefact_changed,
    artefact_dependents=_artefact_dependents,
    review_adapters={RISK_ARTEFACT_TYPE: RISK_REVIEW_ADAPTER},
    principal_references=_principal_references(),
    mcp_tools=build_mcp_tools(),
    mcp_guidance=_MCP_GUIDANCE,
    mcp_record_types=with_mcp_parts(MCP_RECORD_TYPES, MCP_PARTS),
    mcp_settings=MCP_SETTINGS,
    mcp_vocabularies=MCP_VOCABULARIES,
    mcp_retire_report_tools=True,
    configuration_sections=CONFIGURATION_SECTIONS,
    mcp_id_sources={"review_id": "list_risk_reviews"},
    health_providers=HEALTH_PROVIDERS,
    roles=(
        ModuleRoleDefinition(
            role_key="risk_manager", name="Risk Manager",
            description=(
                "Edits, archives and attaches evidence to the project's Risks, and manages the project's Risk types. "
                "Any project member may propose a Risk."
            ),
            scope="project", permissions=(RISK_MANAGE_PERMISSION,),
        ),
        ModuleRoleDefinition(
            role_key="risk_acceptor", name="Risk Acceptor",
            description=(
                "Accepts a Risk's residual risk (moves it to Accepted). Distinct from Risk Manager: accepting is a "
                "separate sign-off from managing the risk."
            ),
            scope="project", permissions=(RISK_ACCEPT_PERMISSION,),
        ),
        ModuleRoleDefinition(
            role_key="risk_type_admin", name="Risk Type Admin",
            description=(
                "Manages the organisation's shared Risk type vocabulary and the Likelihood/Consequence/Detectability "
                "scoring levels, default model, rating bands and cell ratings."
            ),
            scope="org",
        ),
    ),
)
