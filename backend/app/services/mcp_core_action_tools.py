"""
Module: services.mcp_core_action_tools

The `actions` toolset of the MCP server, and the requirement ordering tool: declarations over the existing action,
requirement-action link and requirement move routes (`routers.actions`, `routers.action_types`,
`routers.requirements.actions`, `routers.requirements.core`).

Responsibilities:
- `ACTION_MCP_TOOLS`: one declaration per tool, published through `services.mcp_core_tools.CORE_MCP_TOOLS`.
- `ACTION_MCP_GUIDANCE`: how to use them, shown in the generated reference of the agent skill.

Design decisions:
- Each tool is a verified proxy of one route, so the route's own permission, role and lock rules apply; nothing here widens
  access. Linking and unlinking follow the route's rule that an approved requirement's actions change only through a
  change request.
- `update_action` merges: the route replaces every field, so the server carries the current values and an omitted argument
  keeps its value (an explicit `null` clears the assignee or the due date).
- Archiving is the delete: an action is never removed, so its history and links stay readable.

Dependencies: `app.modules.registry` (`McpToolDefinition`), `services.mcp_core_declare`.
"""

from __future__ import annotations

from app.modules.registry import McpToolDefinition
from app.services.mcp_core_declare import body_param as _body
from app.services.mcp_core_declare import param as _param
from app.services.mcp_core_declare import path_param as _path

_TOOLSET = "actions"
_TYPES_PATH = "/api/v1/projects/{project_id}/action-types"
_TYPE_PATH = f"{_TYPES_PATH}/{{action_type_id}}"

_PROJECT = _path("project_id", "The project. Find it with `list_projects`.")
_ACTION = _path("action_id", "The action. Find it with `list_actions`.")
_TYPE = _path("action_type_id", "The action type. Find it with `list_action_types`.")
_REQUIREMENT = _path("requirement_id", "The requirement. Find it with `list_requirements`.")

_ASSIGNEE = _body(
    "assignee", "object",
    'Who is to do it: {"type": "user" | "org_group" | "project_group", "id": uuid}. Find the values with `find_assignees`; '
    "null leaves it unassigned.",
    nullable=True,
)
_DUE_DATE = _body("due_date", "date", "The calendar day it is due (YYYY-MM-DD), the planner's own day; null clears it.", nullable=True)
_ACTION_TYPE = _body(
    "action_type_id", "uuid", "The kind of action. Find it with `list_action_types`.", required=True,
)
_CREATE_BODY = [
    _body("title", "string", "A short name for the task.", required=True),
    _body("description", "string", "What is to be done and how it is judged complete (Markdown)."),
    _ACTION_TYPE, _ASSIGNEE, _DUE_DATE,
]

ACTION_MCP_GUIDANCE = (
    "Actions: an action is a task (a review, a test) with its own code, owned by the project and linked to the "
    "requirements it serves. Read the project's action types with `list_action_types` (add one with "
    "`create_action_type` only when asked to: the list applies to the whole project), create with `create_action` (or "
    "`create_and_link_action` to link it at once), and record the result for each requirement the action serves with "
    "`record_action_result` (Passed or Failed, with a note; `clear_action_result` removes one). An action has no outcome "
    "of its own, so the same action can pass for one requirement and fail for another. A link to a requirement that is approved is "
    "refused (409): such a change goes through a change request. Archiving hides an action without losing its history. "
    "`move_requirement` changes where a requirement sits in its list and is allowed only while the current stage is in "
    "an open status."
)

ACTION_MCP_TOOLS: tuple[McpToolDefinition, ...] = (
    McpToolDefinition(
        name="list_action_types",
        description=(
            "Lists the kinds of action the project offers, in order (its own, or those of the nearest parent project when "
            "it has none). Use an `id` as the `action_type_id` of an action."
        ),
        toolset=_TOOLSET, method="GET", path_template=_TYPES_PATH, params=[_PROJECT],
    ),
    McpToolDefinition(
        name="create_action_type",
        description=(
            "Adds a kind of action to the project, at the end of its list. A project with no type of its own offers its nearest "
            "parent's: the first type added to it replaces that inherited list in the project, so add every type it is still to "
            "offer. Entries whose `project_id` is another project are inherited. Needs the right to manage the project; a name in "
            "use answers 400."
        ),
        toolset=_TOOLSET, method="POST", path_template=_TYPES_PATH,
        params=[_PROJECT, _body("name", "string", "The type's name, for example `Inspection`.", required=True)],
    ),
    McpToolDefinition(
        name="rename_action_type",
        description=(
            "Renames one of the project's own action types; its actions keep the type. An inherited type answers 404: rename it in the "
            "project that owns it. A name in use answers 400, and a type that a governance setting names answers 409 with the reason."
        ),
        toolset=_TOOLSET, method="PATCH", path_template=_TYPE_PATH,
        params=[_PROJECT, _TYPE, _body("name", "string", "The new name.", required=True)],
    ),
    McpToolDefinition(
        name="move_action_type",
        description=(
            "Changes the place of one of the project's own action types in the order people choose from. Send `position` "
            "(a repeated call leaves the same order) or `direction` (each call moves again)."
        ),
        toolset=_TOOLSET, method="POST", path_template=f"{_TYPE_PATH}/move",
        params=[
            _PROJECT, _TYPE,
            _body("position", "integer", "The 1-based place the type takes, 1 being the first. Send this or `direction`."),
            _body("direction", "string", "`up` or `down`: one place earlier or later. Send this or `position`."),
        ],
    ),
    McpToolDefinition(
        name="delete_action_type",
        description=(
            "Deletes one of the project's own action types. A type that actions use answers 409 with their number unless "
            "`reassign_to_id` names the type they change to. The last type of a project without a parent, and a type that a "
            "governance setting names, are refused (409). Confirm with the person first: it cannot be undone."
        ),
        toolset=_TOOLSET, method="DELETE", path_template=_TYPE_PATH,
        params=[
            _PROJECT, _TYPE,
            _param(
                "reassign_to_id", "uuid", "query",
                "Another of the project's own types, which the type's actions change to. Find it with `list_action_types`.",
            ),
        ],
    ),
    McpToolDefinition(
        name="list_actions",
        description=(
            "Lists the project's actions with their code, type, results (`result_summary`), assignee, due date and comment count. Archived "
            "actions are left out unless `include_archived` is true."
        ),
        toolset=_TOOLSET, method="GET", path_template="/api/v1/projects/{project_id}/actions",
        params=[
            _PROJECT,
            _param(
                "outcome_status", "string", "query",
                "Only actions by result: `failed` (a Failed result), `completed` (every use Passed) or `pending` (a use with no result).",
            ),
            _param("action_type_id", "uuid", "query", "Only actions of this kind. Find it with `list_action_types`."),
            _param("include_archived", "boolean", "query", "True to include archived actions. Default false."),
        ],
    ),
    McpToolDefinition(
        name="get_action",
        description="Reads one action: its code, type, title, description, assignee, due date and its results per requirement.",
        toolset=_TOOLSET, method="GET", path_template="/api/v1/projects/{project_id}/actions/{action_id}",
        params=[_PROJECT, _ACTION],
    ),
    McpToolDefinition(
        name="list_action_requirements",
        description="Lists the active requirements an action is linked to, by code and name.",
        toolset=_TOOLSET, method="GET", path_template="/api/v1/projects/{project_id}/actions/{action_id}/requirements",
        params=[_PROJECT, _ACTION],
    ),
    McpToolDefinition(
        name="create_action",
        description=(
            "Creates an action that is linked to no requirement yet; use `create_and_link_action` to create and link in one "
            "step. Needs a stakeholder, manager or administrator role."
        ),
        toolset=_TOOLSET, method="POST", path_template="/api/v1/projects/{project_id}/actions",
        params=[_PROJECT, *_CREATE_BODY],
    ),
    McpToolDefinition(
        name="update_action",
        description=(
            "Edits an action. Prefer `record_action_result` to record a result; the legacy `outcome_status` (`pending`, "
            "`completed` or `failed`) applies Passed, Failed or none to every requirement the action serves. Needs a "
            "stakeholder, manager or administrator role."
        ),
        toolset=_TOOLSET, method="PATCH", merge=True, path_template="/api/v1/projects/{project_id}/actions/{action_id}",
        params=[
            _PROJECT, _ACTION,
            _body("title", "string", "A short name for the task."),
            _body("description", "string", "What is to be done and how it is judged complete (Markdown)."),
            _body("action_type_id", "uuid", "The kind of action. Find it with `list_action_types`."),
            _ASSIGNEE, _DUE_DATE,
            _body("outcome_status", "string", "Legacy: `pending`, `completed` or `failed`, applied to every requirement served."),
        ],
    ),
    McpToolDefinition(
        name="record_action_result",
        description=(
            "Records (or replaces) the result of an action for one requirement it serves: `passed` or `failed`, with an "
            "optional note. Omit `requirement_id` only for an action that serves no requirement. Answers 400 when the "
            "action does not serve that requirement. Needs a stakeholder, manager or administrator role."
        ),
        toolset=_TOOLSET, method="PUT", path_template="/api/v1/projects/{project_id}/actions/{action_id}/results",
        params=[
            _PROJECT, _ACTION,
            _body("requirement_id", "uuid", "The requirement the result is for. Find it with `list_action_requirements`.", nullable=True),
            _body("result", "string", "`passed` or `failed`.", required=True),
            _body("note", "string", "What was found (up to 1000 characters).", nullable=True),
        ],
    ),
    McpToolDefinition(
        name="clear_action_result",
        description=(
            "Clears the result of an action for one requirement (omit `requirement_id` for an action that serves none). "
            "Clearing a result that is not recorded changes nothing. Needs a stakeholder, manager or administrator role."
        ),
        toolset=_TOOLSET, method="DELETE", path_template="/api/v1/projects/{project_id}/actions/{action_id}/results",
        params=[
            _PROJECT, _ACTION,
            _param("requirement_id", "uuid", "query", "The requirement whose result is cleared."),
        ],
    ),
    McpToolDefinition(
        name="archive_action",
        description=(
            "Archives an action: it leaves the default list but keeps its history and links. Answers 409 when it is already "
            "archived. Needs the project manager role."
        ),
        toolset=_TOOLSET, method="POST", path_template="/api/v1/projects/{project_id}/actions/{action_id}/archive",
        params=[_PROJECT, _ACTION],
    ),
    McpToolDefinition(
        name="unarchive_action",
        description=(
            "Restores an archived action to the default list; an action that is not archived is left as it is. Needs the "
            "project manager role."
        ),
        toolset=_TOOLSET, method="POST", path_template="/api/v1/projects/{project_id}/actions/{action_id}/unarchive",
        params=[_PROJECT, _ACTION],
    ),
    McpToolDefinition(
        name="list_requirement_actions",
        description="Lists the actions linked to a requirement, each with the link that joins them (`link_id`).",
        toolset=_TOOLSET, method="GET", path_template="/api/v1/projects/{project_id}/requirements/{requirement_id}/actions",
        params=[_PROJECT, _REQUIREMENT],
    ),
    McpToolDefinition(
        name="link_action_to_requirement",
        description=(
            "Links an existing action to a requirement. Answers 400 when they are already linked and 409 when the "
            "requirement is approved (its actions then change only through a change request)."
        ),
        toolset=_TOOLSET, method="POST", path_template="/api/v1/projects/{project_id}/requirements/{requirement_id}/actions",
        params=[_PROJECT, _REQUIREMENT, _body("action_id", "uuid", "The action to link. Find it with `list_actions`.", required=True)],
    ),
    McpToolDefinition(
        name="unlink_action_from_requirement",
        description=(
            "Removes the link between an action and a requirement; the action itself stays. Answers 404 when they are not "
            "linked and 409 when the requirement is approved."
        ),
        toolset=_TOOLSET, method="DELETE",
        path_template="/api/v1/projects/{project_id}/requirements/{requirement_id}/actions/{action_id}",
        params=[_PROJECT, _REQUIREMENT, _ACTION],
    ),
    McpToolDefinition(
        name="create_and_link_action",
        description=(
            "Creates an action and links it to a requirement in one step, so a retry after a failure does not leave an "
            "unlinked duplicate. Answers 409 when the requirement is approved."
        ),
        toolset=_TOOLSET, method="POST",
        path_template="/api/v1/projects/{project_id}/requirements/{requirement_id}/actions/create-and-link",
        params=[_PROJECT, _REQUIREMENT, *_CREATE_BODY],
    ),
    McpToolDefinition(
        name="move_requirement",
        description=(
            "Changes a requirement's place among the requirements of its component and category. Send `position` (a repeated "
            "call leaves the same order) or `direction` (each call moves again). Allowed only "
            "while the current stage is in an open status (409 otherwise) and not for an archived requirement; needs a "
            "stakeholder, manager or administrator role. This changes the requirement's `sort_order` (read it from the "
            "answer to see the new position; moving the first one up, or the last one down, succeeds and changes nothing), "
            "not its stage or component. List tools order by code unless asked otherwise, so the move shows in "
            "`sort_order`, not in the order of a list."
        ),
        toolset="requirements", method="POST", path_template="/api/v1/projects/{project_id}/requirements/{requirement_id}/move",
        params=[
            _PROJECT, _REQUIREMENT,
            _body(
                "position", "integer",
                "The 1-based place the requirement takes in its component and category, 1 being the first. Send this or `direction`.",
            ),
            _body("direction", "string", "`up` or `down`: one place earlier or later. Send this or `position`."),
        ],
    ),
)
