"""
Module: modules.workflow_capture.constants

The identifiers shared by the Workflow Capture module's files: the module key, its artefact types and code prefixes,
its sub-component keys, its role keys and the Fine-Grained Access Control permission atoms the roles carry. Kept free of imports from the rest of the
module so any file can use it without an import cycle.
"""

from __future__ import annotations

from app.models.enums import PermissionLevel
from app.services.permissions import encode_permission

WORKFLOW_CAPTURE_MODULE_KEY = "workflow_capture"

WORKFLOW_ARTEFACT_TYPE = "workflow"
STEP_ARTEFACT_TYPE = "workflow_step"

#: The record types a lane may name as its actor. They belong to other modules, which are soft dependencies: a type is
#: offered only while its module is enabled.
ACTOR_TYPES = ("persona", "stakeholder", "stakeholder_group", "architecture_element")
#: The actor types whose name is personal data (`services.record_policy`).
PERSONAL_ACTOR_TYPES = frozenset({"stakeholder"})
#: The link type kept between a workflow and each record its lanes name.
ACTOR_LINK_NAME = "Involves"
#: The phrases of the link type that says a workflow replaces another (`supersession`).
SUPERSEDES_LINK_NAME = "Supersedes"
SUPERSEDED_BY_LINK_NAME = "Is superseded by"

WORKFLOW_CODE_PREFIX = "WFL"
STEP_CODE_PREFIX = "STP"

#: Longest name or title, and longest long-text value, a request accepts.
NAME_MAX = 200
TEXT_MAX = 20000
#: Longest note given with a version or a lifecycle move.
COMMENT_MAX = 2000
#: The audit entity type of a change to one of the module's settings.
SETTING_ENTITY_TYPE = "workflow_setting"

#: Largest numbers one workflow holds: steps, explicit connections, pools and lanes together, stages, areas, and how
#: deep steps nest.
MAX_STEPS = 500
MAX_FLOWS = 1000
#: The most connections one request makes together with a new step.
MAX_STEP_CONNECTIONS = 20
MAX_LANES = 100
MAX_STAGES = 100
MAX_AREAS = 20
MAX_DEPTH = 8
#: Longest BPMN file an import accepts, in bytes of UTF-8 (and so the longest text a request may carry).
MAX_BPMN_BYTES = 1_000_000

#: The project's workflows (their steps, pools, lanes, areas, stages and connections).
WORKFLOW_SUBCOMPONENT_KEY = "workflow"
#: The organisation's own workflows, offered to every project of the organisation. Organisation-only: a project
#: cannot switch it, only the organisation administrator.
ORGANIZATION_WORKFLOWS_SUBCOMPONENT_KEY = "organization_workflows"

#: Edits workflows and their steps at project scope.
WORKFLOW_AUTHOR_ROLE = "workflow_author"
#: Approves a workflow submitted for review at project scope.
WORKFLOW_APPROVER_ROLE = "workflow_approver"
#: The organisation-scope counterparts, for organisation-owned workflows.
ORG_WORKFLOW_AUTHOR_ROLE = "org_workflow_author"
ORG_WORKFLOW_APPROVER_ROLE = "org_workflow_approver"

WORKFLOW_MANAGE_PERMISSION = encode_permission(WORKFLOW_ARTEFACT_TYPE, PermissionLevel.MANAGE.value)
STEP_MANAGE_PERMISSION = encode_permission(STEP_ARTEFACT_TYPE, PermissionLevel.MANAGE.value)
WORKFLOW_APPROVE_PERMISSION = encode_permission(WORKFLOW_ARTEFACT_TYPE, PermissionLevel.APPROVE_BASELINE.value)
