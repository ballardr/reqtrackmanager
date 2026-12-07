"""
Module: services.mcp_core_stage_tools

The `stages` toolset of the MCP server: declarations over the existing stage, workflow, component status and status
schedule routes (`routers.projects.stages`, `component_stages`, `stage_phase_plans`, `routers.stage_workflows`).

Responsibilities:
- `STAGE_MCP_TOOLS`: one declaration per tool, published through `services.mcp_core_tools.CORE_MCP_TOOLS`.
- `STAGE_MCP_GUIDANCE`: how to use them, shown in the generated reference of the agent skill.

Design decisions:
- Each tool is a verified proxy of one route, so the route's own permission dependency, version rules and refusals apply;
  nothing here widens access.
- A move that approves or completes (entering a locked or closed status, or leaving a locked one) is gated in the route,
  never in a tool: over the MCP channel the project and its organisation must both have enabled AI approval.
- A workflow position is called a status in every description; the identifiers keep the stored name `phase_id`.

Dependencies: `app.modules.registry` (`McpToolDefinition`).
"""

from __future__ import annotations

from app.modules.registry import McpToolDefinition
from app.services.mcp_core_declare import body_param as _body
from app.services.mcp_core_declare import param as _param
from app.services.mcp_core_declare import path_param as _path

_TOOLSET = "stages"


_PROJECT = _path("project_id", "The project. Find it with `list_projects`.")
_ORGANIZATION = _path("organization_id", "The organisation. Find it with `list_organizations`.")
_STAGE = _path("stage_id", "The stage. Find it with `list_stages`.")
_COMPONENT = _path("component_id", "The component. Find it with `list_components`.")
_PROJECT_WORKFLOW = _path("workflow_id", "The workflow. Find it with `list_stage_workflows`.")
_ORGANIZATION_WORKFLOW = _path("workflow_id", "The organisation workflow. Find it with `list_organization_stage_workflows`.")

_STATUS_ID = (
    "The status to move to: a `phase_id` of the stage's workflow. Find it with `list_stage_workflows` (each workflow lists "
    "its statuses in order, with the kind of each) and compare it with the stage's current `phase_id`."
)
_CASCADE = _body(
    "cascade_to_requirements", "boolean",
    "Only when the status is a closed one: also marks the stage's approved requirements completed. Needs the right to "
    "manage the project. Default false.",
)
_WORKFLOW_BODY = [
    _body("name", "string", "The workflow's name.", required=True),
    _body(
        "phases", "array",
        "The statuses in order, the first being the starting status: `{name, kind}` with `kind` one of `open`, `review`, "
        "`locked`, `on_hold`, `closed`. A status that already exists is sent with its `id` so it keeps its "
        "identity (and its schedule); one without an `id` is created and one left out is removed.",
        required=True,
    ),
]

STAGE_MCP_GUIDANCE = (
    "Stages: a stage moves through the statuses of its workflow (`list_stage_workflows`). The kind of the status decides "
    "what a move does: entering a locked status approves the stage's draft requirements and writes a baseline, entering a "
    "closed status completes the stage. Moves that approve or complete (into a locked or closed status, or out of a locked "
    "one) are refused over this connection unless the organisation and the project have both enabled AI approval; ask the "
    "person to make that move in the application otherwise. Before deleting a stage read `get_stage_usage`: a delete "
    "moves its requirements and change request proposals to the stage named in `reassign_to` and is refused for a stage "
    "with a baseline. A create that names an existing stage answers 409, so a retry cannot add a second one. `move_stage` changes the order "
    "of the stages (prefer `position`, which a retry repeats safely); `set_stage_status` changes a status."
)

STAGE_MCP_TOOLS: tuple[McpToolDefinition, ...] = (
    McpToolDefinition(
        name="create_stage",
        description=(
            "Creates a stage at the end of the project's stage list, at the starting status of the chosen workflow. "
            "Answers 409 when the project already has a stage of that name. Notifies the project's members."
        ),
        toolset=_TOOLSET, method="POST", path_template="/api/v1/projects/{project_id}/stages",
        params=[
            _PROJECT,
            _body("name", "string", "The stage's name.", required=True),
            _body("workflow_id", "uuid", "The workflow it follows. Find it with `list_stage_workflows`; omit for the project's default workflow."),
        ],
    ),
    McpToolDefinition(
        name="update_stage",
        description=(
            "Renames a stage, moves it to the start of another workflow, or sets its owner. Only the arguments you send "
            "change. A workflow change is refused unless the stage is still in an open status with no baseline."
        ),
        toolset=_TOOLSET, method="PATCH", path_template="/api/v1/projects/{project_id}/stages/{stage_id}",
        params=[
            _PROJECT, _STAGE,
            _body("name", "string", "The new name."),
            _body("workflow_id", "uuid", "Another workflow, from `list_stage_workflows`."),
            _body(
                "owner", "object",
                'Who is reminded about the stage\'s status schedule: {"type": "user" | "org_group" | "project_group", "id": uuid}. '
                "Find the values with `find_assignees`; null clears it.",
                nullable=True,
            ),
        ],
    ),
    McpToolDefinition(
        name="delete_stage",
        description=(
            "Deletes a stage after moving every requirement and change request proposal that targets it to `reassign_to`. "
            "Refused (409) for a stage with an approved baseline, and a project's only stage cannot be deleted. Read "
            "`get_stage_usage` first."
        ),
        toolset=_TOOLSET, method="DELETE", path_template="/api/v1/projects/{project_id}/stages/{stage_id}",
        params=[
            _PROJECT, _STAGE,
            _param(
                "reassign_to", "uuid", "query",
                "A different stage of the project that takes over the records. Find it with `list_stages`.", required=True,
            ),
        ],
    ),
    McpToolDefinition(
        name="move_stage",
        description=(
            "Changes a stage's place in the project's stage order, which sets the order stages are listed in and the range "
            "a requirement's stage span covers. Send `position` (the 1-based place the stage takes; a repeated call "
            "leaves the same order) or `direction` (`up` is one place earlier, `down` one place later; each call moves "
            "again). Returns every stage in the new order. Only the order changes: the stage's status, baselines and "
            "requirements are untouched. This changes the order of stages, not the status of one: use `set_stage_status` "
            "to change a status."
        ),
        toolset=_TOOLSET, method="POST", path_template="/api/v1/projects/{project_id}/stages/{stage_id}/move",
        params=[
            _PROJECT, _STAGE,
            _body("position", "integer", "The 1-based place the stage takes, 1 being the first stage. Send this or `direction`."),
            _body("direction", "string", "`up` or `down`: one place earlier or later. Send this or `position`."),
        ],
    ),
    McpToolDefinition(
        name="get_stage_usage",
        description=(
            "Previews what a stage holds: the requirements and change request proposals that target it, its component "
            "tracks and status schedule rows, and its baselines, with whether a delete would be refused and why."
        ),
        toolset=_TOOLSET, method="GET", path_template="/api/v1/projects/{project_id}/stages/{stage_id}/usage",
        params=[_PROJECT, _STAGE],
    ),
    McpToolDefinition(
        name="set_stage_status",
        description=(
            "Moves a stage to another status of its own workflow. Moves are free in either direction; the kind of the "
            "status decides what happens (a locked status writes a baseline and approves the stage's draft requirements, "
            "a closed status completes the stage). A move into or out of a locked status needs the project manager "
            "role or a role the approval rules name. Over this connection a move into a locked or closed status, or out "
            "of a locked one, is refused (403) unless the organisation and the project have both enabled AI approval; it is "
            "recorded as made via MCP. Every other move is unaffected."
        ),
        toolset=_TOOLSET, method="POST", path_template="/api/v1/projects/{project_id}/stages/{stage_id}/transition",
        params=[_PROJECT, _STAGE, _body("phase_id", "uuid", _STATUS_ID, required=True), _CASCADE],
    ),
    McpToolDefinition(
        name="list_stage_workflows",
        description=(
            "Lists the workflows the project can use, each with its statuses in order (`phases`: `id`, `name`, `kind`), "
            "who follows it, whether the project may choose it (`offered`) and whether it is inherited. Use the status "
            "`id` as the `phase_id` of a move or a schedule."
        ),
        toolset=_TOOLSET, method="GET", path_template="/api/v1/projects/{project_id}/stage-workflows", params=[_PROJECT],
    ),
    McpToolDefinition(
        name="create_stage_workflow",
        description=(
            "Creates a workflow for this project only. Answers 409 where the organisation does not allow a project its own "
            "workflows."
        ),
        toolset=_TOOLSET, method="POST", path_template="/api/v1/projects/{project_id}/stage-workflows",
        params=[_PROJECT, *_WORKFLOW_BODY],
    ),
    McpToolDefinition(
        name="replace_stage_workflow",
        description=(
            "Replaces one of the project's own workflows: its name and its statuses in order. An organisation workflow "
            "cannot be changed here. Read the workflow with `list_stage_workflows` first and send every status you keep "
            "with its `id`; a status in use cannot be removed."
        ),
        toolset=_TOOLSET, method="PUT", path_template="/api/v1/projects/{project_id}/stage-workflows/{workflow_id}",
        params=[_PROJECT, _PROJECT_WORKFLOW, *_WORKFLOW_BODY],
    ),
    McpToolDefinition(
        name="delete_stage_workflow",
        description=(
            "Deletes one of the project's own workflows that no stage follows, or hides an organisation workflow in this "
            "project (stages already following it keep it). The project must keep at least one workflow."
        ),
        toolset=_TOOLSET, method="DELETE", path_template="/api/v1/projects/{project_id}/stage-workflows/{workflow_id}",
        params=[_PROJECT, _PROJECT_WORKFLOW],
    ),
    McpToolDefinition(
        name="list_organization_stage_workflows",
        description="Lists the organisation's own workflows with their statuses (needs an organisation administrator).",
        toolset=_TOOLSET, method="GET", path_template="/api/v1/orgs/{organization_id}/stage-workflows", params=[_ORGANIZATION],
    ),
    McpToolDefinition(
        name="create_organization_stage_workflow",
        description="Creates an organisation workflow, offered to every project of the organisation (needs an organisation administrator).",
        toolset=_TOOLSET, method="POST", path_template="/api/v1/orgs/{organization_id}/stage-workflows",
        params=[_ORGANIZATION, *_WORKFLOW_BODY],
    ),
    McpToolDefinition(
        name="replace_organization_stage_workflow",
        description=(
            "Replaces an organisation workflow's name and statuses in order. Read it with "
            "`list_organization_stage_workflows` first and send every status you keep with its `id`."
        ),
        toolset=_TOOLSET, method="PUT", path_template="/api/v1/orgs/{organization_id}/stage-workflows/{workflow_id}",
        params=[_ORGANIZATION, _ORGANIZATION_WORKFLOW, *_WORKFLOW_BODY],
    ),
    McpToolDefinition(
        name="delete_organization_stage_workflow",
        description="Deletes an organisation workflow that no stage or track follows (409 otherwise).",
        toolset=_TOOLSET, method="DELETE", path_template="/api/v1/orgs/{organization_id}/stage-workflows/{workflow_id}",
        params=[_ORGANIZATION, _ORGANIZATION_WORKFLOW],
    ),
    McpToolDefinition(
        name="get_component_stage_statuses",
        description=(
            "Reads whether component statuses are on for the project and, when they are, every component's status in every "
            "stage: its workflow, status, owner, whether it applies and the statuses it cannot move to."
        ),
        toolset=_TOOLSET, method="GET", path_template="/api/v1/projects/{project_id}/component-stages", params=[_PROJECT],
    ),
    McpToolDefinition(
        name="set_component_statuses_mode",
        description=(
            "Turns component statuses on or off for the project, or follows the nearest parent project (null). Changes "
            "the project's own setting only."
        ),
        toolset=_TOOLSET, method="PUT", path_template="/api/v1/projects/{project_id}/component-phases-settings",
        params=[_PROJECT, _body("mode", "string", "`on`, `off`, or null to follow the nearest parent project.", nullable=True)],
        replaces=True,
    ),
    McpToolDefinition(
        name="update_component_stage_track",
        description=(
            "Changes one component's track within one stage: the workflow it follows, whether the stage applies to it, or "
            "its owner. Only the arguments you send change. A workflow or applicability change is refused unless the track "
            "is in an open status with no baseline of its own."
        ),
        toolset=_TOOLSET, method="PATCH",
        path_template="/api/v1/projects/{project_id}/components/{component_id}/stages/{stage_id}/track",
        params=[
            _PROJECT, _COMPONENT, _STAGE,
            _body("workflow_id", "uuid", "Another workflow from `list_stage_workflows`; null returns to the stage's workflow.", nullable=True),
            _body("not_applicable", "boolean", "True when the stage takes no part in the component."),
            _body(
                "owner", "object",
                'Who is reminded about the track and may move it: {"type": "user" | "org_group" | "project_group", "id": uuid}. '
                "Find the values with `find_assignees`; null clears it.",
                nullable=True,
            ),
        ],
    ),
    McpToolDefinition(
        name="set_component_stage_status",
        description=(
            "Moves one component's track to another status of its workflow. Allowed to a project manager and the track's "
            "owner. A locked status baselines only that component's requirements for the stage; a closed one completes "
            "the track. Over this connection a move into a locked or closed status, or out of a locked one, is refused "
            "(403) unless the organisation and the project have both enabled AI approval; it is recorded as made via MCP."
        ),
        toolset=_TOOLSET, method="POST",
        path_template="/api/v1/projects/{project_id}/components/{component_id}/stages/{stage_id}/transition",
        params=[_PROJECT, _COMPONENT, _STAGE, _body("phase_id", "uuid", _STATUS_ID, required=True), _CASCADE],
    ),
    McpToolDefinition(
        name="get_status_schedule",
        description=(
            "Reads the project's status schedule: the expected range and the actual start and completion of each status "
            "of each stage (and of each component's track), and the days before a status starts that its reminder is sent."
        ),
        toolset=_TOOLSET, method="GET", path_template="/api/v1/projects/{project_id}/phase-plans", params=[_PROJECT],
    ),
    McpToolDefinition(
        name="set_status_schedule",
        description=(
            "Sets or clears the expected range of one status of a stage, or of a component's track within it. Both dates "
            "left out clears the range (the actual dates are kept). The start must not be after the end."
        ),
        toolset=_TOOLSET, method="PUT", path_template="/api/v1/projects/{project_id}/stages/{stage_id}/phase-plan",
        params=[
            _PROJECT, _STAGE,
            _body("phase_id", "uuid", "The status of the workflow that applies. Find it with `list_stage_workflows`.", required=True),
            _body("component_id", "uuid", "The component whose track the status belongs to; omit for the stage's own status."),
            _body("expected_from", "date", "The expected first day (YYYY-MM-DD), the planner's own calendar day.", nullable=True),
            _body("expected_to", "date", "The expected last day (YYYY-MM-DD).", nullable=True),
        ],
        replaces=True,
    ),
    McpToolDefinition(
        name="set_status_reminder_days",
        description="Sets how many days before a status's expected start its reminder is sent, or follows the nearest parent project (null).",
        toolset=_TOOLSET, method="PUT", path_template="/api/v1/projects/{project_id}/phase-reminder-settings",
        params=[_PROJECT, _body("lead_days", "integer", "Days (0 to 365); null follows the nearest parent project.", nullable=True)],
        replaces=True,
    ),
)
