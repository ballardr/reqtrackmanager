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

from app.modules.registry import McpToolDefinition, ResolvedMcpTool, resolve_mcp_tool
from app.services.mcp_core_action_tools import ACTION_MCP_GUIDANCE, ACTION_MCP_TOOLS
from app.services.mcp_core_record_guidance import RECORD_MCP_GUIDANCE
from app.services.mcp_core_stage_tools import STAGE_MCP_GUIDANCE, STAGE_MCP_TOOLS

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
)


def build_core_mcp_tool_manifest() -> list[ResolvedMcpTool]:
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
