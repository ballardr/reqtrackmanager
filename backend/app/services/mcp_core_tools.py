"""
Module: services.mcp_core_tools

The core tools of the MCP server that are declared, not hand-written: each is a verified proxy call to one core REST route,
published through the same manifest (`GET /api/v1/system/modules/mcp-tools`) as the tools modules contribute.

Responsibilities:
- `CORE_MCP_TOOLS`: the declarations (the `stages` toolset's are in `mcp_core_stage_tools`, the `actions` toolset's in
  `mcp_core_action_tools`). A name is never prefixed and never equals a module tool's or a hand-written tool's name
  (`backend/tests/test_mcp_core_tools.py`).
- Each declaration names its `toolset`, a key of `mcp-server/toolsets.py` (`backend/tests/test_mcp_core_tools.py`).
- `build_core_mcp_tool_manifest`: resolves each against the application's own routes (`registry.resolve_mcp_tool`), so a
  tool whose route does not exist, resolves to an approval action or carries an unknown parameter type is left out and logged.

Design decisions:
- A new core tool is a declaration here, never a function in `mcp-server/server.py`, so its schema, enum and null details
  come from the route's request model, and the manifest tests, the generated reference and the discovery guard cover it.
- The route must be under `/api/v1/`; the route's own permission dependency decides who may call it, as for a module tool.

Dependencies: `app.modules.registry`, the application's routes (imported when the manifest is built).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field

from app.modules.registry import (
    MCP_CORE_OWNER,
    McpFamilyManifest,
    McpPart,
    McpRecordType,
    McpSetting,
    McpToolDefinition,
    McpVocabulary,
    ResolvedMcpRecordType,
    ResolvedMcpTool,
    get_all_registered_artefact_types,
    resolve_mcp_families,
    resolve_mcp_tool,
    with_mcp_parts,
)
from app.services.mcp_core_action_tools import ACTION_MCP_GUIDANCE, ACTION_MCP_TOOLS
from app.services.mcp_core_record_guidance import RECORD_MCP_GUIDANCE
from app.services.mcp_core_stage_tools import STAGE_MCP_GUIDANCE, STAGE_MCP_TOOLS
from app.services.mcp_core_stale_tools import STALE_MCP_GUIDANCE, STALE_MCP_TOOLS

logger = logging.getLogger(__name__)

_ORGANIZATION = {
    "name": "organization_id", "type": "uuid", "required": True, "in": "path",
    "description": "The organisation. Find it with `list_organizations`.",
}
_PROJECT = {
    "name": "project_id", "type": "uuid", "required": True, "in": "path",
    "description": "The project. Find it with `list_projects`.",
}

#: How to use the core tools declared here; shown first in the generated reference of the agent skill.
CORE_MCP_GUIDANCE = (
    "People: `get_current_user` says who the caller is. A record's owner, assignee, decision maker or reviewer is a principal, "
    '`{"type": "user" | "org_group" | "project_group", "id": uuid}`; `find_assignees` returns exactly the values a record of '
    "the project accepts, found by name, handle or email address (no email address is returned), and "
    "`list_project_members` lists the members with their roles and the project's groups. When two results look alike, ask "
    "the person which one is meant.\n\n"
    "Configuration: `get_project_configuration` reads how a project is set up (stages and their statuses, types, custom "
    "fields, lifecycles, approval rules, code prefixes, link types, modules, the caller's roles). Read the sections a task "
    "needs before creating or changing a record, so a value is chosen from what the project allows.\n\n"
    + STAGE_MCP_GUIDANCE
    + "\n\n"
    + ACTION_MCP_GUIDANCE
    + "\n\n"
    + STALE_MCP_GUIDANCE
    + "\n\n"
    + RECORD_MCP_GUIDANCE
)

CORE_MCP_TOOLS: tuple[McpToolDefinition, ...] = (
    McpToolDefinition(
        name="get_current_user",
        description=(
            "Says who the caller is in an organisation: the identifier, display name and handle. Use the identifier "
            "when a record's owner or assignee is the caller."
        ),
        toolset="projects",
        method="GET",
        path_template="/api/v1/orgs/{organization_id}/people/me",
        params=[_ORGANIZATION],
    ),
    McpToolDefinition(
        name="get_project_configuration",
        description=(
            "Reads how a project is configured: its effective settings, as they apply after inheritance from parent projects "
            "and the organisation and after hidden organisation defaults are left out. Name the `sections` you need, for "
            "example `stages`, `types`, `lifecycles`, `approvals`, `code_prefixes`, `link_types`, `modules`, `my_roles`; "
            "omit it to read every section you may read. A section you may not read is listed in `withheld` with the reason, "
            "and `available` lists every section of the project with its name and whether you can read it. Sections of a "
            "module appear only while that module is on, as `<module>.<section>` (for example `decisions.decision_types`). "
            "Read only: it never contains a secret or an integration setting. Use it before creating a record, to choose a "
            "type, a status, a required custom field or a link type the project accepts."
        ),
        toolset="projects",
        method="GET",
        path_template="/api/v1/projects/{project_id}/configuration",
        params=[
            _PROJECT,
            {"name": "sections", "type": "string", "required": False, "in": "query",
             "description": "Comma-separated section addresses to read, for example `stages,types`. Omit for every readable section."},
        ],
    ),
    McpToolDefinition(
        name="get_record_expectations",
        description=(
            "Says what the project expects of a record: the links and fields its traceability rules and baseline policy ask for. "
            "Read it before you create a record of a type (without `record_id`), and with `record_id` to see what one record "
            "still lacks. Each entry has a `level` (`blocking`, `warning` or `note`), `enforced_at` (what is refused until it is "
            "satisfied), and `needs`: a `field` to fill, a `link` (the `records` that satisfy it, each with its sub-type and "
            "conditions, and the `link_types` that make it: pass the `link_type_id` and `direction` when you create the link), or "
            "a `group` of these where `all` or `any` must be met. `applies_when` and `subtype` limit the records it is asked of. A "
            "link with a `maximum` of 0 must not be made; another link with no `link_types` is made by the record type's own tool. "
            "Then look for records that satisfy each link: read the titles with `list_records` of its types, or use "
            "`search_records` with one distinctive word at a time. Link only to one that truly relates to this record, and "
            "report the gap when you find none. Empty "
            "when the project expects nothing."
        ),
        toolset="projects",
        method="GET",
        path_template="/api/v1/projects/{project_id}/artefacts/{record_type}/expectations",
        params=[
            _PROJECT,
            {"name": "record_type", "type": "string", "required": True, "in": "path",
             "description": "The record type, for example `requirement`, or a type from `list_record_types`."},
            {"name": "record_id", "type": "uuid", "required": False, "in": "query",
             "description": "A record's UUID, to read only what it still lacks. Find it with `get_record_by_code` or `list_records`."},
        ],
    ),
    McpToolDefinition(
        name="list_organization_resources",
        description="Lists an organisation's shared resource files, the files a record can link to (for example as evidence).",
        toolset="requirements",
        method="GET",
        path_template="/api/v1/orgs/{organization_id}/resources",
        params=[_ORGANIZATION],
    ),
    McpToolDefinition(
        name="find_assignees",
        description=(
            "Finds the users, organisation groups and project groups that a record of the project accepts as an owner, "
            "assignee or decision maker. Each result has a `type` (`user`, `org_group` or `project_group`) and an `id`: pass "
            "them as the principal of the field. Search by name, handle or email address; no email address is returned. "
            "A person's project roles are included only when the project lets the caller read them. When two results look "
            "alike, ask the person which one is meant instead of choosing."
        ),
        toolset="projects",
        method="GET",
        path_template="/api/v1/projects/{project_id}/people/assignees",
        params=[
            _PROJECT,
            {"name": "q", "type": "string", "required": False, "in": "query",
             "description": "A fragment of a name, a handle (with or without @) or an email address."},
            {"name": "limit", "type": "integer", "required": False, "in": "query",
             "description": "The most results of each kind (1 to 100, default 20)."},
        ],
    ),
    McpToolDefinition(
        name="list_project_members",
        description=(
            "Lists the project's members with their effective roles, and its groups with their roles and members. When the "
            "project limits the member list to project managers and the caller is not one, `members` is null and "
            "`members_withheld` is true; the groups are still listed."
        ),
        toolset="projects",
        method="GET",
        path_template="/api/v1/projects/{project_id}/people",
        params=[
            _PROJECT,
            {"name": "q", "type": "string", "required": False, "in": "query",
             "description": "A fragment of a member's name or handle."},
            {"name": "limit", "type": "integer", "required": False, "in": "query",
             "description": "The most members returned (1 to 500); omit for every member."},
            {"name": "offset", "type": "integer", "required": False, "in": "query",
             "description": "The members to skip, for the next page."},
        ],
    ),
    *STAGE_MCP_TOOLS,
    *ACTION_MCP_TOOLS,
    *STALE_MCP_TOOLS,
)


@dataclass(frozen=True)
class CoreMcpFamilies:
    """The generic-tool families the declared core tools belong to, in the shape a module declares them
    (`registry.McpFamilyOwner`): record types, parts, vocabularies and the tools that stay typed with their reasons.

    Attributes:
        key: Always `core`, so published names carry no prefix.
        mcp_record_types: Record types of core artefact types, with their parts.
        mcp_settings: Setting groups.
        mcp_vocabularies: Entry lists.
        mcp_kept_typed: `{reason: tool names}` for the declared tools no generic family serves.
        mcp_retire_report_tools: Always false: core declares no report tools.
    """

    key: str = MCP_CORE_OWNER
    mcp_record_types: Mapping[str, McpRecordType] = field(default_factory=dict)
    mcp_settings: Mapping[str, McpSetting] = field(default_factory=dict)
    mcp_vocabularies: Mapping[str, McpVocabulary] = field(default_factory=dict)
    mcp_kept_typed: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    mcp_retire_report_tools: bool = False

    @property
    def artefact_types(self) -> frozenset[str]:
        """The registered artefact types a core record type may be declared for."""
        return frozenset(get_all_registered_artefact_types())


CORE_MCP_FAMILIES = CoreMcpFamilies(
    mcp_record_types=with_mcp_parts(
        {
            "requirement_action": McpRecordType(
                label="Action", summary="Work to do about requirements, such as a verification or a review.",
                list_tool="list_actions", get_tool="get_action", create_tool="create_action", update_tool="update_action",
                moves={"archive": "archive_action", "unarchive": "unarchive_action"},
                retire_typed_tools=True,
            ),
        },
        {
            "requirement_action": {
                "requirement": McpPart(
                    label="Requirement",
                    summary="The requirements an action serves, read only: link or unlink through the requirement's own part `action`.",
                    list_tool="list_action_requirements",
                    retire_typed_tools=True,
                ),
            },
            "requirement": {
                "action": McpPart(
                    label="Action",
                    summary="The actions linked to a requirement: create links an existing action to it (its id in `fields`), delete unlinks.",
                    list_tool="list_requirement_actions",
                    create_tool="link_action_to_requirement", delete_tool="unlink_action_from_requirement",
                    retire_typed_tools=True,
                ),
            },
        },
    ),
    mcp_vocabularies={
        "action_types": McpVocabulary(
            label="Action types", summary="The kinds of action a project offers.", list_tool="list_action_types",
            create_tool="create_action_type", changes={"rename": "rename_action_type", "move": "move_action_type"},
            delete_tool="delete_action_type",
            retire_typed_tools=True,
        ),
        "stale_policy": McpVocabulary(
            label="Stale record policy", summary="A project's thresholds for reminding about and abandoning idle records, per record type.",
            list_tool="get_stale_policy", create_tool="set_stale_policy", delete_tool="delete_stale_policy",
            retire_typed_tools=True,
        ),
        "organization_stale_policy": McpVocabulary(
            label="Organisation stale record policy",
            summary="An organisation's thresholds for reminding about and abandoning idle records, per record type.",
            list_tool="get_organization_stale_policy", create_tool="set_organization_stale_policy",
            delete_tool="delete_organization_stale_policy", retire_typed_tools=True,
        ),
        "stages": McpVocabulary(
            label="Stages", summary="A project's stages in order (read them with `list_stages`).", create_tool="create_stage",
            changes={"update": "update_stage", "move": "move_stage"}, delete_tool="delete_stage",
            retire_typed_tools=True,
        ),
        "stage_workflows": McpVocabulary(
            label="Stage workflows", summary="A project's stage workflows: the statuses a stage moves through.",
            list_tool="list_stage_workflows", create_tool="create_stage_workflow",
            changes={"replace": "replace_stage_workflow"}, delete_tool="delete_stage_workflow",
            retire_typed_tools=True,
        ),
        "organization_stage_workflows": McpVocabulary(
            label="Organisation stage workflows", summary="An organisation's stage workflows, offered to its projects.",
            list_tool="list_organization_stage_workflows", create_tool="create_organization_stage_workflow",
            changes={"replace": "replace_organization_stage_workflow"}, delete_tool="delete_organization_stage_workflow",
            retire_typed_tools=True,
        ),
    },
    mcp_kept_typed={
        "A lookup every task starts with (who the caller is, how a project is configured, who may be assigned): always "
        "listed so no task needs a family first.": (
            "get_current_user", "get_project_configuration", "find_assignees", "list_project_members",
            "list_organization_resources",
        ),
        "What a project expects of a record of any type: one read that names the type, needed before and after every create.": (
            "get_record_expectations",
        ),
        "A confirmation that a record is still needed, with the rights check of its own.": ("confirm_still_needed",),
        "A requirement's move between components and categories, with its own validation of both.": ("move_requirement",),
        "A stage status move, schedule or usage read, with the workflow rules of its own.": (
            "get_stage_usage", "set_stage_status", "get_component_stage_statuses", "set_component_statuses_mode",
            "update_component_stage_track", "set_component_stage_status", "get_status_schedule", "set_status_schedule",
            "set_status_reminder_days",
        ),
        "An action's result recorded against a requirement, or created and linked in one step, with effects of their own.": (
            "create_and_link_action", "record_action_result", "clear_action_result",
        ),
    },
)


def _build_core_manifests() -> tuple[list[ResolvedMcpTool], list[ResolvedMcpRecordType], McpFamilyManifest]:
    """Resolves the declared core tools and the generic-tool families over them.

    Returns:
        The tools (each with its family set), the core record types and the other families.
    """
    return resolve_mcp_families(CORE_MCP_FAMILIES, _resolve_core_tools())


def build_core_mcp_record_type_manifest() -> list[ResolvedMcpRecordType]:
    """The core record types the generic record tools reach (a core type declared over core tools)."""
    return _build_core_manifests()[1]


def build_core_mcp_family_manifest() -> McpFamilyManifest:
    """The parts, settings, vocabularies and reports of the core tools."""
    return _build_core_manifests()[2]


def build_core_mcp_tool_manifest() -> list[ResolvedMcpTool]:
    """The declared core tools, each with its generic-tool family.

    Returns:
        The tools that passed verification, in declaration order; a failure is logged and leaves that tool out.
    """
    return _build_core_manifests()[0]


def _resolve_core_tools() -> list[ResolvedMcpTool]:
    """Resolves the declared core tools against the application's routes.

    Returns:
        The tools that passed verification, in declaration order; a failure is logged and leaves that tool out.
    """
    from app.main import app

    routes: dict[tuple[str, str], object] = {}
    for route in app.routes:
        path = getattr(route, "path", None)
        if path is None or not path.startswith("/api/v1/"):
            continue
        for method in getattr(route, "methods", None) or ():
            routes[(path, method.upper())] = route
    resolved: list[ResolvedMcpTool] = []
    for tool in CORE_MCP_TOOLS:
        item = resolve_mcp_tool(tool, tool.name, "core", routes, tool.toolset)
        if item is not None:
            resolved.append(item)
    return resolved
