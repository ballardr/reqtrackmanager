"""
Module: modules.workflow_capture.module

Registers Workflow Capture through `MODULE_DEFINITION`: entitlement and enablement (three levels, like every module),
the author and approver roles for projects and for the organisation, and the sub-components `workflow` and
`organization_workflows`.

`implemented=False` and `default_enabled=False`: the module registers no records, endpoints, navigation entry or
bundle data yet, so the organisation administration screen lists it as unavailable. A fresh install is switched on
through the server default table, never through `default_enabled`.
"""

from __future__ import annotations

from app.modules.registry import (
    ModuleDefinition,
    ModuleRoleDefinition,
    ModuleSubComponentDefinition,
)
from app.modules.workflow_capture.constants import (
    ORG_WORKFLOW_APPROVER_ROLE,
    ORG_WORKFLOW_AUTHOR_ROLE,
    ORGANIZATION_WORKFLOWS_SUBCOMPONENT_KEY,
    STEP_MANAGE_PERMISSION,
    WORKFLOW_APPROVE_PERMISSION,
    WORKFLOW_APPROVER_ROLE,
    WORKFLOW_AUTHOR_ROLE,
    WORKFLOW_CAPTURE_MODULE_KEY,
    WORKFLOW_MANAGE_PERMISSION,
    WORKFLOW_SUBCOMPONENT_KEY,
)

_NO_DATA = "The module stores no records yet, so there is nothing to export."

MODULE_DEFINITION = ModuleDefinition(
    key=WORKFLOW_CAPTURE_MODULE_KEY,
    name="Workflow Capture",
    description=(
        "Document how stakeholders use a system as a written step outline, a BPMN 2.0 diagram or a service "
        "blueprint, then link each step to pain points, requirements and personas."
    ),
    version="0.1.0",
    default_enabled=False,
    implemented=False,
    get_router=lambda: None,
    no_org_bundle=_NO_DATA,
    no_project_bundle=_NO_DATA,
    sub_components=(
        ModuleSubComponentDefinition(key=WORKFLOW_SUBCOMPONENT_KEY, name="Workflows", default_enabled=True),
        ModuleSubComponentDefinition(
            key=ORGANIZATION_WORKFLOWS_SUBCOMPONENT_KEY, name="Organisation-level workflows", default_enabled=True,
            organization_only=True,
        ),
    ),
    roles=(
        ModuleRoleDefinition(
            role_key=WORKFLOW_AUTHOR_ROLE, name="Workflow Author",
            description="Creates and edits the project's workflows, their diagrams and steps.",
            scope="project", permissions=(WORKFLOW_MANAGE_PERMISSION, STEP_MANAGE_PERMISSION),
        ),
        ModuleRoleDefinition(
            role_key=WORKFLOW_APPROVER_ROLE, name="Workflow Approver",
            description=(
                "Approves the project's workflows submitted for review. The author of a workflow cannot approve it."
            ),
            scope="project", permissions=(WORKFLOW_APPROVE_PERMISSION,),
        ),
        ModuleRoleDefinition(
            role_key=ORG_WORKFLOW_AUTHOR_ROLE, name="Organisation Workflow Author",
            description="Creates and edits the organisation's own workflows, their diagrams and steps.",
            scope="org", permissions=(WORKFLOW_MANAGE_PERMISSION, STEP_MANAGE_PERMISSION),
        ),
        ModuleRoleDefinition(
            role_key=ORG_WORKFLOW_APPROVER_ROLE, name="Organisation Workflow Approver",
            description=(
                "Approves the organisation's own workflows submitted for review. The author of a workflow cannot "
                "approve it."
            ),
            scope="org", permissions=(WORKFLOW_APPROVE_PERMISSION,),
        ),
    ),
)
