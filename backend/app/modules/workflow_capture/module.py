"""
Module: modules.workflow_capture.module

Registers Workflow Capture through `MODULE_DEFINITION`: documented workflows, with their one set of steps, lanes, areas,
stages and flows, owned by a project or by the organisation.

Registered contributions:
- Roles: `workflow_author` and `workflow_approver` (project) and their organisation counterparts. Authors carry the
  `manage` atoms of both record types and approvers the `approve_baseline` atom of a workflow only, so no role holds both.
- Sub-components `workflow` (project) and `organization_workflows` (organisation only).
- `artefact_types` `workflow` (`WFL-nnn`) and `workflow_step` (`STP-nnn`) with summary providers, search, report fields,
  record tables, comments, scaling probes, dataset generators and link type seeds.
- A workflow's state path (`lifecycles.py`), its health figure and the flow check and review guard settings as configuration sections. A
  step follows its workflow.
- `org_bundle_hooks` / `project_bundle_hooks` (`export.py`): the records are template records and the settings
  template configuration.
- `principal_references` (a workflow's owner) and the file-ownership hook for workflow attachments.
- The workflow type (`workflow_types.py`): its list is seeded for each new organisation (`on_org_created`), a workflow's
  type is its Traceability `record_subtypes` entry, an approval right may name one (`subtype_providers`) and a rule may
  name the project's own (`record_subtype_options`); a step's rule condition reads its workflow's type.
- `reports` (`reports.py`: five project reports) and `mcp_tools` (`mcp_tools.py`
  with the report tools), with `mcp_guidance` from `mcp_guidance.md`.
- `frontend_manifest`: one "Workflows" navigation entry; pages are served by
  `frontend/src/modules/workflow_capture/module.ts`.

`default_enabled=False`: an organisation opts in; a fresh install is switched on through the server default table.
"""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.enums import LinkFlow
from app.models.project import Project
from app.modules.registry import (
    LinkTypeSeed,
    ModuleDefinition,
    ModuleFrontendManifest,
    ModuleOrgBundleHooks,
    ModuleProjectBundleHooks,
    ModuleRoleDefinition,
    ModuleSubComponentDefinition,
    PerfDatasetGenerator,
    PrincipalReference,
    RecordCopier,
    SeedHook,
    with_mcp_parts,
)
from app.modules.seams import ReviewDateSchedule, RuleConditionField
from app.modules.workflow_capture import actors, workflow_types
from app.modules.workflow_capture import export as workflow_export
from app.modules.workflow_capture.attachments import (
    NO_RECORD_ATTACHMENTS,
    RECORD_ATTACHMENTS,
    resolve_file_owner_project_id,
)
from app.modules.workflow_capture.comments import RECORD_COMMENTS
from app.modules.workflow_capture.configuration import CONFIGURATION_SECTIONS
from app.modules.workflow_capture.configuration_checks import CONFIGURATION_CHECKS
from app.modules.workflow_capture.configuration_settings import CONFIGURATION_SETTINGS
from app.modules.workflow_capture.constants import (
    ACTOR_LINK_NAME,
    ACTOR_TYPES,
    ORG_WORKFLOW_APPROVER_ROLE,
    ORG_WORKFLOW_AUTHOR_ROLE,
    ORGANIZATION_WORKFLOWS_SUBCOMPONENT_KEY,
    SETTING_ENTITY_TYPE,
    STEP_ARTEFACT_TYPE,
    STEP_CODE_PREFIX,
    STEP_MANAGE_PERMISSION,
    SUPERSEDED_BY_LINK_NAME,
    SUPERSEDES_LINK_NAME,
    WORKFLOW_APPROVE_PERMISSION,
    WORKFLOW_APPROVER_ROLE,
    WORKFLOW_ARTEFACT_TYPE,
    WORKFLOW_AUTHOR_ROLE,
    WORKFLOW_CAPTURE_MODULE_KEY,
    WORKFLOW_CODE_PREFIX,
    WORKFLOW_MANAGE_PERMISSION,
    WORKFLOW_SUBCOMPONENT_KEY,
)
from app.modules.workflow_capture.copying import copy_workflow_parts, create_workflow_copy
from app.modules.workflow_capture.health import HEALTH_PROVIDERS
from app.modules.workflow_capture.interface_declarations import INTERFACE_GAPS, NO_SCREEN
from app.modules.workflow_capture.lifecycles import LIFECYCLES
from app.modules.workflow_capture.long_text import MARKDOWN_FIELDS, PLAIN_TEXT_FIELDS
from app.modules.workflow_capture.mcp_families import MCP_KEPT_TYPED, MCP_PARTS, MCP_VOCABULARIES
from app.modules.workflow_capture.mcp_record_types import MCP_RECORD_TYPES
from app.modules.workflow_capture.mcp_tools import build_mcp_tools
from app.modules.workflow_capture.models import Workflow, WorkflowStep
from app.modules.workflow_capture.perf_dataset import generate_steps, generate_workflows
from app.modules.workflow_capture.record_tables import NOT_IMPORTABLE, RECORD_TABLES
from app.modules.workflow_capture.report_fields import REPORT_FIELDS
from app.modules.workflow_capture.reports import REPORT_DEFINITIONS
from app.modules.workflow_capture.scaling_probes import SCALING_PROBES
from app.modules.workflow_capture.search import SEARCH_PROVIDERS
from app.modules.workflow_capture.summaries import STEP_SUMMARY_PROVIDER, WORKFLOW_SUMMARY_PROVIDER
from app.services.report_framework import report_mcp_tools

_BOTH = (WORKFLOW_ARTEFACT_TYPE, STEP_ARTEFACT_TYPE)
_PROJECT_ROUTER_PREFIX = f"/api/v1/projects/{{project_id}}/modules/{WORKFLOW_CAPTURE_MODULE_KEY}"

# Hand-written agent usage guidance, embedded in the MCP skill (see ModuleDefinition.mcp_guidance).
_MCP_GUIDANCE = (Path(__file__).parent / "mcp_guidance.md").read_text(encoding="utf-8")

# Seeds name types of other modules; while a module is off its types are simply not offered. "Addresses" and
# "Implements" merge with the link types of the same names. A shared name's source and target lists merge separately, so
# "Addresses" declares only targets its other owners already allow: a further one would be open to their sources too.
LINK_TYPE_SEEDS: tuple[LinkTypeSeed, ...] = (
    LinkTypeSeed(
        "Addresses", "Is addressed by", LinkFlow.NONE, allowed_source_types=_BOTH,
        allowed_target_types=("pain_point", "risk"),
    ),
    LinkTypeSeed(
        "Occurs at", "Is the location of", LinkFlow.NONE, allowed_source_types=("pain_point",), allowed_target_types=_BOTH,
    ),
    LinkTypeSeed(
        "Implements", "Is implemented by", LinkFlow.FORWARD_IS_UPSTREAM, allowed_source_types=("requirement",),
        allowed_target_types=_BOTH,
    ),
    LinkTypeSeed(
        "Changes", "Is changed by", LinkFlow.NONE, allowed_source_types=("requirement",), allowed_target_types=_BOTH,
    ),
    LinkTypeSeed(
        "Performed by", "Performs", LinkFlow.NONE, allowed_source_types=(STEP_ARTEFACT_TYPE,),
        allowed_target_types=("persona", "stakeholder", "stakeholder_group", "architecture_element"),
    ),
    # Kept by `actors.sync_links` from the lanes, so the generic link actions neither offer nor remove it.
    LinkTypeSeed(
        ACTOR_LINK_NAME, "Is involved in", LinkFlow.NONE, allowed_source_types=(WORKFLOW_ARTEFACT_TYPE,),
        allowed_target_types=ACTOR_TYPES, dedicated_endpoint=True,
    ),
    # Made and removed by `supersession` only (it archives the replaced workflow when the replacement is approved), and
    # merged with the "Supersedes" seeds of Context & Strategy and Decisions, which share the phrases.
    LinkTypeSeed(
        SUPERSEDES_LINK_NAME, SUPERSEDED_BY_LINK_NAME, LinkFlow.NONE, allowed_source_types=(WORKFLOW_ARTEFACT_TYPE,),
        allowed_target_types=(WORKFLOW_ARTEFACT_TYPE,), dedicated_endpoint=True,
    ),
)


_ACTIVITY_ACTION_KINDS = {
    **dict.fromkeys(
        (
            "lane_added", "lane_updated", "lane_deleted", "area_added", "areas_added", "area_updated", "area_deleted",
            "stage_added", "stage_updated", "stage_deleted", "flow_added", "flow_updated", "flow_deleted",
            "views_changed", "places_changed", "moved", "version_restored", "changed_in_review",
        ),
        "edited",
    ),
    **dict.fromkeys(("revision_started", "returned_to_draft", "reinstated", "revision_discarded"), "status"),
}


def get_router() -> APIRouter | None:
    """The organisation router; imported lazily to avoid an import cycle with this module's own registration."""
    from app.modules.workflow_capture.router import router

    return router


def get_project_router() -> APIRouter | None:
    """The project router; imported lazily like `get_router`."""
    from app.modules.workflow_capture.project_router import router

    return router


def _artefact_ids_in_organization(db: Session, organization_id: uuid.UUID) -> set[uuid.UUID]:
    """`ModuleDefinition.artefact_ids_in_organization`: every workflow and step of the organisation and its projects, for
    organisation deletion's polymorphic cleanup."""
    project_ids = select(Project.id).where(Project.organization_id == organization_id)
    found: set[uuid.UUID] = set()
    for model in (Workflow, WorkflowStep):
        found |= set(db.scalars(select(model.id).where(
            or_(model.project_id.in_(project_ids), model.organization_id == organization_id)
        )))
    return found


MODULE_DEFINITION = ModuleDefinition(
    key=WORKFLOW_CAPTURE_MODULE_KEY,
    no_screen=NO_SCREEN,
    interface_gaps=INTERFACE_GAPS,
    name="Workflow Capture",
    description=(
        "Document how stakeholders use a system as one set of steps, shown as an outline, a BPMN 2.0 diagram or a "
        "service blueprint, then link each step to pain points, requirements and personas."
    ),
    version="0.1.0",
    default_enabled=False,
    implemented=True,
    get_router=get_router,
    get_project_router=get_project_router,
    resolve_file_owner_project_id=resolve_file_owner_project_id,
    models_import_path="app.modules.workflow_capture.models",
    migrations_dir="app/modules/workflow_capture/migrations",
    artefact_types=_BOTH,
    default_code_prefixes={WORKFLOW_ARTEFACT_TYPE: WORKFLOW_CODE_PREFIX, STEP_ARTEFACT_TYPE: STEP_CODE_PREFIX},
    artefact_type_labels={WORKFLOW_ARTEFACT_TYPE: "Workflow", STEP_ARTEFACT_TYPE: "Step"},
    artefact_ids_in_organization=_artefact_ids_in_organization,
    artefact_summary_providers={
        WORKFLOW_ARTEFACT_TYPE: WORKFLOW_SUMMARY_PROVIDER, STEP_ARTEFACT_TYPE: STEP_SUMMARY_PROVIDER,
    },
    search_providers=SEARCH_PROVIDERS,
    review_dates={WORKFLOW_ARTEFACT_TYPE: ReviewDateSchedule()},
    markdown_fields=MARKDOWN_FIELDS,
    plain_text_fields=PLAIN_TEXT_FIELDS,
    report_fields=REPORT_FIELDS,
    record_attachments=RECORD_ATTACHMENTS,
    no_record_attachments=NO_RECORD_ATTACHMENTS,
    record_tables=RECORD_TABLES,
    not_importable=NOT_IMPORTABLE,
    record_copiers={WORKFLOW_ARTEFACT_TYPE: RecordCopier(create=create_workflow_copy, copy_parts=copy_workflow_parts)},
    not_copyable={
        STEP_ARTEFACT_TYPE: "A step is a part of its workflow; copying the workflow copies its steps.",
    },
    record_comments=RECORD_COMMENTS,
    scaling_probes=SCALING_PROBES,
    seed_hooks=(
        SeedHook("demo", "late_records", "app.modules.workflow_capture.seed_demo:seed_late_records", 90),
        SeedHook("demo", "summary", "app.modules.workflow_capture.seed_demo:seed_summary", 90),
    ),
    perf_generators={
        WORKFLOW_ARTEFACT_TYPE: PerfDatasetGenerator(generate=generate_workflows, order=200),
        STEP_ARTEFACT_TYPE: PerfDatasetGenerator(generate=generate_steps, order=201),
    },
    reports=REPORT_DEFINITIONS,
    mcp_tools=build_mcp_tools(_PROJECT_ROUTER_PREFIX)
    + report_mcp_tools(REPORT_DEFINITIONS, project_router_prefix=_PROJECT_ROUTER_PREFIX),
    mcp_guidance=_MCP_GUIDANCE,
    mcp_record_types=with_mcp_parts(MCP_RECORD_TYPES, MCP_PARTS),
    mcp_vocabularies=MCP_VOCABULARIES,
    mcp_kept_typed=MCP_KEPT_TYPED,
    mcp_retire_report_tools=True,
    mcp_id_sources={
        "lane_id": "get_workflow", "area_id": "get_workflow", "stage_id": "get_workflow", "flow_id": "get_workflow",
        "workflow_type_id": "list_workflow_types",
    },
    link_type_seeds=LINK_TYPE_SEEDS,
    link_detail_providers={WORKFLOW_ARTEFACT_TYPE: actors.link_details},
    on_record_deleted=actors.forget_record,
    principal_references=(
        PrincipalReference(model=Workflow, field="owner", label="workflow owners", audit_entity_type=WORKFLOW_ARTEFACT_TYPE),
    ),
    not_creatable_from_links={
        STEP_ARTEFACT_TYPE: "A step exists only inside a workflow, so it is created in it.",
    },
    lifecycles=LIFECYCLES,
    no_record_rights={
        WORKFLOW_ARTEFACT_TYPE: "Its page reads what the person may do from the workflow's own response (`capabilities`).",
        STEP_ARTEFACT_TYPE: "Its page reads what the person may do from the workflow's own response (`capabilities`).",
    },
    approved_change={"workflow": "revision_draft"},
    no_lifecycle={STEP_ARTEFACT_TYPE: "A step has no status of its own; it follows its workflow."},
    status_follows={STEP_ARTEFACT_TYPE: WORKFLOW_ARTEFACT_TYPE},
    health_providers=HEALTH_PROVIDERS,
    configuration_checks=CONFIGURATION_CHECKS,
    configuration_settings=CONFIGURATION_SETTINGS,
    configuration_sections=CONFIGURATION_SECTIONS,
    activity_action_kinds=_ACTIVITY_ACTION_KINDS,
    activity_metadata_types={
        SETTING_ENTITY_TYPE: "structure", workflow_types.ORG_ENTITY_TYPE: "structure",
        f"project_{workflow_types.PROJECT_ENTITY_TYPE}": "structure",
    },
    on_org_created=workflow_types.seed_org_defaults,
    record_subtypes={WORKFLOW_ARTEFACT_TYPE: workflow_types.record_subtypes},
    record_subtype_options={WORKFLOW_ARTEFACT_TYPE: workflow_types.subtype_options},
    subtype_providers={WORKFLOW_ARTEFACT_TYPE: workflow_types.subtype_names},
    rule_condition_fields=(
        RuleConditionField(
            key="workflow_type", label="Workflow type", value_kind="text", values=workflow_types.step_workflow_types,
            options=workflow_types.step_type_options, artefact_types=(STEP_ARTEFACT_TYPE,),
            sub_component=WORKFLOW_SUBCOMPONENT_KEY,
        ),
    ),
    org_bundle_hooks=ModuleOrgBundleHooks(
        export=workflow_export.export_org_data, import_=workflow_export.import_org_data,
        export_files=workflow_export.export_org_files, import_records=workflow_export.import_org_records,
    ),
    project_bundle_hooks=ModuleProjectBundleHooks(
        export=workflow_export.export_project_data, import_=workflow_export.import_project_data,
        template_configuration_keys=frozenset({
            workflow_export.SETTINGS_KEY, workflow_export.PROJECT_TYPES_KEY, workflow_export.HIDDEN_TYPES_KEY,
        }),
        template_record_keys=frozenset({workflow_export.PROJECT_KEY, workflow_export.LINKS_KEY}),
        template_reset=workflow_export.reset_for_template,
    ),
    frontend_manifest=ModuleFrontendManifest(
        tier="installed",
        nav_label="Workflows",
        nav_path=f"/projects/{{project_id}}/modules/{WORKFLOW_CAPTURE_MODULE_KEY}",
        nav_icon="network",
        nav_sub_component=WORKFLOW_SUBCOMPONENT_KEY,
    ),
    sub_components=(
        ModuleSubComponentDefinition(
            key=WORKFLOW_SUBCOMPONENT_KEY, name="Workflows", default_enabled=True, artefact_types=_BOTH,
        ),
        ModuleSubComponentDefinition(
            key=ORGANIZATION_WORKFLOWS_SUBCOMPONENT_KEY, name="Organisation-level workflows", default_enabled=True,
            organization_only=True,
        ),
    ),
    roles=(
        ModuleRoleDefinition(
            role_key=WORKFLOW_AUTHOR_ROLE, name="Workflow Author",
            description="Creates and edits the project's workflows and their steps.",
            scope="project", permissions=(WORKFLOW_MANAGE_PERMISSION, STEP_MANAGE_PERMISSION),
        ),
        ModuleRoleDefinition(
            role_key=WORKFLOW_APPROVER_ROLE, name="Workflow Approver",
            description="Approves the project's workflows submitted for review.",
            scope="project", permissions=(WORKFLOW_APPROVE_PERMISSION,),
        ),
        ModuleRoleDefinition(
            role_key=ORG_WORKFLOW_AUTHOR_ROLE, name="Organisation Workflow Author",
            description="Creates and edits the organisation's own workflows and their steps.",
            scope="org", permissions=(WORKFLOW_MANAGE_PERMISSION, STEP_MANAGE_PERMISSION),
        ),
        ModuleRoleDefinition(
            role_key=ORG_WORKFLOW_APPROVER_ROLE, name="Organisation Workflow Approver",
            description="Approves the organisation's own workflows submitted for review.",
            scope="org", permissions=(WORKFLOW_APPROVE_PERMISSION,),
        ),
    ),
)
