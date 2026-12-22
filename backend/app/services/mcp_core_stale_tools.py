"""
Module: services.mcp_core_stale_tools

The MCP tools for the stale record policy and the "Still needed" confirmation: declarations over the routes in
`routers.stale_policy`.

Responsibilities:
- `STALE_MCP_TOOLS`: the policy of a project and of an organisation (read, set one row, remove one row) and the
  confirmation that a record is still needed, published through `services.mcp_core_tools.CORE_MCP_TOOLS`.
- `STALE_MCP_GUIDANCE`: how to use them, shown in the generated reference of the agent skill.

Design decisions:
- Each tool is a verified proxy of one route, so the route's own permission rules apply: reading the policy needs
  membership, changing it needs the settings right of the project or an organisation administrator, and confirming needs
  the right to abandon the record, its creator or its owner.
- The policy tools are the entries of two vocabularies (`stale_policy`, `organization_stale_policy`) declared in
  `services.mcp_core_tools`, so a connection reaches them through the generic vocabulary tools and the typed names are not
  listed.

Dependencies: `app.modules.registry` (`McpToolDefinition`), `services.mcp_core_declare`.
"""

from __future__ import annotations

from app.modules.registry import McpToolDefinition
from app.services.mcp_core_declare import body_param as _body
from app.services.mcp_core_declare import path_param as _path

_TOOLSET = "records"

_PROJECT = _path("project_id", "The project. Find it with `list_projects`.")
_ORGANIZATION = _path("organization_id", "The organisation. Find it with `list_organizations`.")
_RECORD = _path("record_id", "The record's UUID (from `list_records` or `get_record_by_code`).")

_ROW_BODY = [
    _body("artefact_type", "string", "The registered record type, or `*` for every record type that has a working state.", required=True),
    _body("remind_after_days", "integer", "Whole days without activity before the reminder (1 to 3650).", required=True),
    _body(
        "abandon_after_days", "integer",
        "Whole days without activity before the record is abandoned automatically; more than `remind_after_days`. Null "
        "sends reminders only.",
        nullable=True,
    ),
    _body("post_comment", "boolean", "Whether the reminder is also posted as a comment by the System user."),
    _body(
        "abandon_reason_id", "uuid",
        "An organisation reason (kind Abandoned) recorded on an automatic abandon instead of Inactive; null uses Inactive.",
        nullable=True,
    ),
]

STALE_MCP_GUIDANCE = (
    "Stale records: a draft or a record under review with no activity (an edit, new version, move, comment, link, "
    "attachment, tag or a `confirm_still_needed`) for `remind_after_days` is reminded about once; with "
    "`abandon_after_days` set, a reminded record that stays idle is abandoned automatically with the reason Inactive "
    "(`restart_record` reverses it). The thresholds are set per record type or `*`, by the organisation, the project and "
    "a governance profile; the shortest applies and a project cannot lengthen a profile's. `get_record_end_state` shows a "
    "record's `stale` standing and whether the caller `can_confirm` it is still needed."
)

STALE_MCP_TOOLS: tuple[McpToolDefinition, ...] = (
    McpToolDefinition(
        name="get_stale_policy",
        description=(
            "Reads a project's stale record thresholds: its own rows and, per record type, the thresholds in force with the "
            "source (organisation, project or governance profile) that decided each."
        ),
        toolset=_TOOLSET, method="GET", path_template="/api/v1/projects/{project_id}/stale-policy", params=[_PROJECT],
    ),
    McpToolDefinition(
        name="set_stale_policy",
        description=(
            "Sets the project's thresholds for one record type (or `*`), replacing that row. A threshold longer than the "
            "organisation's or a governance profile's has no effect. Needs the project settings right."
        ),
        toolset=_TOOLSET, method="POST", path_template="/api/v1/projects/{project_id}/stale-policy",
        params=[_PROJECT, *_ROW_BODY],
    ),
    McpToolDefinition(
        name="delete_stale_policy",
        description="Removes the project's thresholds for one record type (or `*`). Needs the project settings right.",
        toolset=_TOOLSET, method="DELETE", path_template="/api/v1/projects/{project_id}/stale-policy/{artefact_type}",
        params=[_PROJECT, {
            "name": "artefact_type", "type": "string", "required": True, "in": "path",
            "description": "The record type of the row, or `*`.", "nullable": False,
        }],
    ),
    McpToolDefinition(
        name="get_organization_stale_policy",
        description="Reads an organisation's stale record thresholds and what is in force for the records it owns itself.",
        toolset=_TOOLSET, method="GET", path_template="/api/v1/orgs/{organization_id}/stale-policy", params=[_ORGANIZATION],
    ),
    McpToolDefinition(
        name="set_organization_stale_policy",
        description=(
            "Sets the organisation's thresholds for one record type (or `*`), replacing that row; they apply to every "
            "project. Needs an organisation administrator."
        ),
        toolset=_TOOLSET, method="POST", path_template="/api/v1/orgs/{organization_id}/stale-policy",
        params=[_ORGANIZATION, *_ROW_BODY],
    ),
    McpToolDefinition(
        name="delete_organization_stale_policy",
        description="Removes the organisation's thresholds for one record type (or `*`). Needs an organisation administrator.",
        toolset=_TOOLSET, method="DELETE", path_template="/api/v1/orgs/{organization_id}/stale-policy/{artefact_type}",
        params=[_ORGANIZATION, {
            "name": "artefact_type", "type": "string", "required": True, "in": "path",
            "description": "The record type of the row, or `*`.", "nullable": False,
        }],
    ),
    McpToolDefinition(
        name="confirm_still_needed",
        description=(
            "Confirms that a draft or a record under review is still needed: the confirmation counts as activity, so the "
            "stale reminder and the automatic abandon start again. Needs the right to abandon the record, or being its "
            "creator or owner."
        ),
        toolset=_TOOLSET, method="POST",
        path_template="/api/v1/projects/{project_id}/artefacts/{artefact_type}/{record_id}/still-needed",
        params=[_PROJECT, {
            "name": "artefact_type", "type": "string", "required": True, "in": "path",
            "description": "The registered record type.", "nullable": False,
        }, _RECORD],
    ),
)
