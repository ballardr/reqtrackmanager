"""
Module: modules.workflow_capture.mcp_tools

Declares Workflow Capture's MCP tools: read workflows, steps, versions and the records linked to them; check a workflow;
write a workflow's diagrams, lanes, stages, steps and flows as an outline; set a lane's actor; move a workflow between
states; derive, adopt and publish; and link what a proposal addresses. The report tools (`report_mcp_tools`) are added in
`module.py`.

Design decisions:
- A tool is a plain proxy to the endpoint the screen calls, so the route's Workflow Author or Approver rights, module and
  sub-component gates and audit event always apply. Tools are project-scoped: the organisation's own workflows have no
  MCP-safe path.
- **Approval stays a person's decision unless the project says otherwise.** Approving a workflow (in review to active) and
  adopting a proposal where approval is required go through `transition_workflow` and `adopt_workflow`; through MCP they
  also need the project's and organisation's AI approval switches, and the audit event is marked "via MCP".
- A BPMN diagram's XML is not exposed: an AI writes the outline (written diagrams, steps, lanes, flows) and a person draws
  the BPMN on screen; a BPMN diagram's steps and flows can still be read and edited as records.
- An update quotes the record's `row_version` (409 when another change came first); an omitted field is unchanged.
- Each deletion tool says what it removes; a record with links or comments is refused unless `delete_links` is set.

Dependencies: `app.modules.registry` (`McpToolDefinition`) only, so the module imports with nothing else loaded.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Literal

from app.modules.registry import McpToolDefinition


def _param(name: str, kind: str, description: str, *, where: str, required: bool = False, nullable: bool = False) -> dict:
    """One tool parameter in the manifest's shape."""
    return {
        "name": name, "type": kind, "required": required, "in": where, "description": description, "nullable": nullable,
    }


def _path(name: str, description: str) -> dict:
    """A required path parameter."""
    return _param(name, "uuid", description, where="path", required=True)


def _body(name: str, kind: str, description: str, *, required: bool = False, nullable: bool = False) -> dict:
    """A body field."""
    return _param(name, kind, description, where="body", required=required, nullable=nullable)


def _query(name: str, kind: str, description: str) -> dict:
    """An optional query filter."""
    return _param(name, kind, description, where="query")


_PROJECT = _path("project_id", "The project.")
_WORKFLOW = _path("workflow_id", "The workflow.")
_DIAGRAM = _path("diagram_id", "The diagram, one of the `diagrams` of the workflow.")
_LANE = _path("lane_id", "The lane, one of the `lanes` of the diagram.")
_STAGE = _path("stage_id", "The stage, one of the `stages` of the service blueprint.")
_STEP = _path("step_id", "The step.")
_FLOW = _path("flow_id", "The flow, one of the `flows` of the diagram.")
_ROW_VERSION = _body(
    "row_version", "integer", "The record's `row_version` as last read (409 when another change came first).", required=True,
)
_INCLUDE_ARCHIVED = _query("include_archived", "boolean", "Also list archived workflows.")
_SEARCH = _query("search", "string", "Text matched against the code, name and description.")
_VIEW = _query(
    "view", "string",
    "While a revision of an active workflow is pending: `draft` for the revision, `active` for the version still served.",
)
_DELETE_LINKS = _query(
    "delete_links", "boolean", "Delete the record even when it has links or comments (they are deleted with it).",
)
_RECORD_TYPE = _query("record_type", "string", "Only records of this type, for example `pain_point`.")

_WORKFLOW_FIELDS = [
    _body("title", "string", "The workflow's title."),
    _body("purpose", "string", "What the workflow is for, in Markdown."),
    _body("description", "string", "How the work is done, in Markdown."),
    _body("perspective", "string", "`current` (how work is done today) or `proposed` (a design that aims to improve it)."),
    _body("lane_label", "string", "What drawings write on a lane: `name`, `name_and_actor` or `actor`."),
    _body(
        "default_failure_description", "string",
        "What happens to any failure not handled by a failure path, in Markdown; the flow check accepts it in place of a "
        "failure path on every activity.",
    ),
    _body("owner", "object", 'Who owns it: {"type": "user" | "org_group" | "project_group", "id": uuid}.'),
]

_STEP_FIELDS = [
    _body("description", "string", "What happens in this step, in Markdown."),
    _body("step_type", "string", "The step's type, for example `task`, `user_task`, `start_event`, `end_event`, `exclusive_gateway`."),
    _body("lane_id", "uuid", "The lane the step is in."),
    _body("stage_id", "uuid", "The stage the step is in (a service blueprint)."),
    _body("position", "integer", "Where the step is in the outline, from 0."),
    _body("called_diagram_id", "uuid", "The diagram a `call_activity` step calls; find candidates in the workflow's `call-targets`."),
]


def _tool(
    name: str, description: str, method: Literal["GET", "POST", "PUT", "DELETE"], path: str, params: list[dict],
) -> McpToolDefinition:
    """A tool whose path is relative to the project router; `build_mcp_tools` puts the router's prefix in front."""
    return McpToolDefinition(name=name, description=description, method=method, path_template=path, params=[_PROJECT, *params])


def _reads() -> list[McpToolDefinition]:
    """The read tools."""
    return [
        _tool(
            "list_workflows",
            "Lists the project's workflows (code, title, perspective, status, owner, counts). Archived ones only on request.",
            "GET", "/workflows",
            [
                _INCLUDE_ARCHIVED, _SEARCH,
                _query("status", "string", "Only workflows in this state: draft, in_review, active or archived."),
                _query("perspective", "string", "Only `current` workflows or only `proposed` ones."),
            ],
        ),
        _tool(
            "get_workflow",
            "One workflow with its diagrams, lanes, stages, steps and flows, its state and the moves you may make, and the "
            "proposals drawn up from it.",
            "GET", "/workflows/{workflow_id}", [_WORKFLOW, _VIEW],
        ),
        _tool(
            "list_steps",
            "Lists the project's steps (code, name, type, lane, workflow); `workflow_id` lists one workflow's steps.",
            "GET", "/steps",
            [
                _query("workflow_id", "uuid", "Only the steps of this workflow."),
                _query("step_type", "string", "Only steps of this type."), _INCLUDE_ARCHIVED, _SEARCH,
            ],
        ),
        _tool("get_step", "One step with where it sits and what it calls.", "GET", "/steps/{step_id}", [_STEP]),
        _tool(
            "check_workflow",
            "The flow check of a workflow: the errors that would stop it being submitted or activated (no start or end event, "
            "an activity with no failure path and no default failure mode, an unreachable step) and the warnings. Changes nothing.",
            "GET", "/workflows/{workflow_id}/check", [_WORKFLOW, _VIEW],
        ),
        _tool(
            "list_versions", "Lists the kept versions of a workflow, newest first.", "GET", "/workflows/{workflow_id}/versions",
            [_WORKFLOW],
        ),
        _tool(
            "get_linked_records",
            "The records linked to a workflow or its steps that you may open (Pain Points, Requirements, Personas, Risks and "
            "others), with the step each is linked to and a count for each type.",
            "GET", "/workflows/{workflow_id}/linked-records", [_WORKFLOW, _RECORD_TYPE],
        ),
        _tool(
            "get_related_records",
            "For a proposal: the records linked to the workflow it was derived from and its steps, each marked with where the "
            "proposal already has an Addresses link to it. Nothing is linked on your behalf.",
            "GET", "/workflows/{workflow_id}/related-records", [_WORKFLOW, _RECORD_TYPE],
        ),
        _tool(
            "get_actor_options",
            "The records a lane may name as its actor: Personas, Stakeholders, Stakeholder Groups and architecture elements.",
            "GET", "/workflows/{workflow_id}/actor-options", [_WORKFLOW],
        ),
        _tool(
            "preview_adopt",
            "What adopting a proposal would do and what stops it: the current workflow it replaces, whether that one can be "
            "archived with it and the proposed workflows it calls. Writes nothing.",
            "GET", "/workflows/{workflow_id}/adopt", [_WORKFLOW],
        ),
        _tool(
            "preview_publish",
            "What publishing a project workflow to the organisation would copy and need a choice for (calls to project "
            "workflows, project actors, an earlier copy). Writes nothing.",
            "GET", "/workflows/{workflow_id}/publish",
            [_WORKFLOW, _query("source", "string", "Which content to publish: `active` (the approved version) or `draft`.")],
        ),
    ]


def _writes() -> list[McpToolDefinition]:
    """The tools that write a workflow's content."""
    return [
        _tool(
            "create_workflow",
            "Creates a workflow in Draft. Add a diagram next (`workflow_capture_add_diagram`), then its lanes, steps and flows.",
            "POST", "/workflows",
            [
                {**_WORKFLOW_FIELDS[0], "required": True}, *_WORKFLOW_FIELDS[1:],
                _body(
                    "derived_from_workflow_id", "uuid",
                    "The current workflow a proposal is drawn up from; to copy its content use `workflow_capture_derive_proposal`.",
                ),
                _body("activate", "boolean", "Also activate it, only where the project needs no approval."),
            ],
        ),
        _tool(
            "update_workflow",
            "Edits a workflow's text, perspective, lane labels, default failure mode or owner. Editing an active workflow "
            "starts a revision that is served only after it is activated again.",
            "PUT", "/workflows/{workflow_id}",
            [_WORKFLOW, _ROW_VERSION, *_WORKFLOW_FIELDS, _body(
                "default_failure_step_id", "uuid", "The step that handles failures not handled otherwise.",
            )],
        ),
        _tool(
            "delete_workflow",
            "Deletes a draft workflow with its diagrams and steps. Archive an active one with `workflow_capture_transition_workflow`.",
            "DELETE", "/workflows/{workflow_id}", [_WORKFLOW, _DELETE_LINKS],
        ),
        _tool(
            "add_diagram",
            "Adds a diagram to a workflow: `written` (an outline of steps), `bpmn` (drawn on screen) or `service_blueprint` "
            "(a grid of lanes and stages).",
            "POST", "/workflows/{workflow_id}/diagrams",
            [_WORKFLOW, _body("name", "string", "The diagram's name.", required=True),
             _body("kind", "string", "`written` (the default), `bpmn` or `service_blueprint`."),
             _body("is_primary", "boolean", "Make it the workflow's main diagram.")],
        ),
        _tool(
            "update_diagram", "Renames or reorders a diagram, or makes it the primary one.", "PUT",
            "/workflows/{workflow_id}/diagrams/{diagram_id}",
            [_WORKFLOW, _DIAGRAM, _ROW_VERSION, _body("name", "string", "The new name."),
             _body("position", "integer", "Where it comes among the diagrams, from 0."),
             _body("is_primary", "boolean", "Make it the primary diagram.")],
        ),
        _tool(
            "delete_diagram", "Deletes a diagram with its steps.", "DELETE", "/workflows/{workflow_id}/diagrams/{diagram_id}",
            [_WORKFLOW, _DIAGRAM, _DELETE_LINKS],
        ),
        _tool(
            "add_lane",
            "Adds a lane (a role, team or system that does the work) or a pool to a diagram; on a service blueprint a lane is a "
            "row with an `area`.",
            "POST", "/workflows/{workflow_id}/diagrams/{diagram_id}/lanes",
            [_WORKFLOW, _DIAGRAM, _body("name", "string", "The lane's name.", required=True),
             _body("kind", "string", "`lane` (the default) or `pool`."),
             _body(
                 "area", "string",
                 "A service blueprint's area: physical_evidence, customer_actions, frontstage_actions, backstage_actions "
                 "or support_processes.",
             )],
        ),
        _tool(
            "update_lane", "Renames or moves a lane.", "PUT", "/workflows/{workflow_id}/diagrams/{diagram_id}/lanes/{lane_id}",
            [_WORKFLOW, _DIAGRAM, _LANE, _body("name", "string", "The new name."), _body("kind", "string", "`lane` or `pool`."),
             _body("area", "string", "A service blueprint's area."), _body("position", "integer", "Where it comes, from 0.")],
        ),
        _tool(
            "set_lane_actor",
            "Names the Persona, Stakeholder, Stakeholder Group or architecture element a lane stands for, or clears it. The "
            "workflow is linked to each record its lanes name. Find candidates with `workflow_capture_get_actor_options`.",
            "PUT", "/workflows/{workflow_id}/diagrams/{diagram_id}/lanes/{lane_id}/actor",
            [_WORKFLOW, _DIAGRAM, _LANE,
             _body(
                 "actor", "object",
                 '{"type": "persona" | "stakeholder" | "stakeholder_group" | "architecture_element", "id": uuid}; null clears it.',
                 required=True, nullable=True,
             )],
        ),
        _tool(
            "delete_lane", "Deletes a lane; its steps stay and lose the lane.", "DELETE",
            "/workflows/{workflow_id}/diagrams/{diagram_id}/lanes/{lane_id}", [_WORKFLOW, _DIAGRAM, _LANE],
        ),
        _tool(
            "add_stage", "Adds a stage (a column) to a service blueprint.", "POST",
            "/workflows/{workflow_id}/diagrams/{diagram_id}/stages",
            [_WORKFLOW, _DIAGRAM, _body("name", "string", "The stage's name.", required=True)],
        ),
        _tool(
            "update_stage", "Renames or moves a stage of a service blueprint.", "PUT",
            "/workflows/{workflow_id}/diagrams/{diagram_id}/stages/{stage_id}",
            [_WORKFLOW, _DIAGRAM, _STAGE, _body("name", "string", "The new name."), _body("position", "integer", "Where it comes, from 0.")],
        ),
        _tool(
            "delete_stage", "Deletes a stage of a service blueprint.", "DELETE",
            "/workflows/{workflow_id}/diagrams/{diagram_id}/stages/{stage_id}", [_WORKFLOW, _DIAGRAM, _STAGE],
        ),
        _tool(
            "add_step",
            "Adds a step to a diagram, after the existing ones unless `position` is given. A process needs one start event and "
            "an end event; an activity needs a failure path or the workflow a default failure mode.",
            "POST", "/workflows/{workflow_id}/diagrams/{diagram_id}/steps",
            [_WORKFLOW, _DIAGRAM, _body("name", "string", "The step's name.", required=True), *_STEP_FIELDS],
        ),
        _tool(
            "update_step", "Edits a step.", "PUT", "/steps/{step_id}",
            [_STEP, _ROW_VERSION, _body("name", "string", "The new name."), *_STEP_FIELDS],
        ),
        _tool(
            "delete_step", "Deletes a step. Its code is never reused.", "DELETE", "/steps/{step_id}", [_STEP, _DELETE_LINKS],
        ),
        _tool(
            "add_flow",
            "Connects two steps of one diagram. A `sequence` flow is the order of work, `message` crosses lanes, `association` "
            "ties a note or data object, and `failure` leaves an activity for what happens when it fails.",
            "POST", "/workflows/{workflow_id}/diagrams/{diagram_id}/flows",
            [_WORKFLOW, _DIAGRAM, _body("source_step_id", "uuid", "The step the flow leaves.", required=True),
             _body("target_step_id", "uuid", "The step the flow reaches.", required=True),
             _body("flow_kind", "string", "`sequence` (the default), `message`, `association` or `failure`."),
             _body("label", "string", "A short label, for example the condition of a branch.")],
        ),
        _tool(
            "update_flow", "Changes a flow's ends, kind or label.", "PUT",
            "/workflows/{workflow_id}/diagrams/{diagram_id}/flows/{flow_id}",
            [_WORKFLOW, _DIAGRAM, _FLOW, _body("source_step_id", "uuid", "The step the flow leaves."),
             _body("target_step_id", "uuid", "The step the flow reaches."), _body("flow_kind", "string", "The flow's kind."),
             _body("label", "string", "The label.")],
        ),
        _tool(
            "delete_flow", "Removes a flow.", "DELETE", "/workflows/{workflow_id}/diagrams/{diagram_id}/flows/{flow_id}",
            [_WORKFLOW, _DIAGRAM, _FLOW],
        ),
    ]


def _process() -> list[McpToolDefinition]:
    """The tools that move a workflow between states, make a proposal and publish."""
    return [
        _tool(
            "transition_workflow",
            "Moves a workflow to `draft`, `in_review`, `active` or `archived`; `get_workflow` lists the moves you may make. "
            "Submitting and activating run the flow check and refuse errors. Where the project requires approval, a draft is "
            "submitted for review and only an approver may activate it; through MCP, approving also needs the project's and "
            "organisation's AI approval switches (otherwise ask a person to approve on screen).",
            "POST", "/workflows/{workflow_id}/transition",
            [_WORKFLOW, _body("to", "string", "The state to move to.", required=True), _ROW_VERSION,
             _body("comment", "string", "Why; required when returning someone else's submission to draft.")],
        ),
        _tool(
            "save_version", "Keeps a version of the workflow as it stands.", "POST", "/workflows/{workflow_id}/versions",
            [_WORKFLOW, _body("comment", "string", "What this version records.")],
        ),
        _tool(
            "derive_proposal",
            "Makes a draft proposal that starts as a copy of a workflow's diagrams, lanes and steps (fresh step codes; links, "
            "comments and tags are not copied). Then link what it addresses with `workflow_capture_link_addresses`.",
            "POST", "/workflows/derive",
            [_body("source_workflow_id", "uuid", "The workflow to copy.", required=True),
             _body("title", "string", "The proposal's title; by default the source's with \" (proposed)\"."),
             _body("source", "string", "Which content to copy: `active` (the approved version, the default) or `draft`.")],
        ),
        _tool(
            "link_addresses",
            "Records that a proposal, or one of its steps, addresses a Pain Point or a Risk. Only link what the proposal "
            "really addresses; the report states what was recorded and no more.",
            "POST", "/workflows/{workflow_id}/addresses",
            [_WORKFLOW, _body("record_type", "string", "`pain_point` or `risk`.", required=True),
             _body(
                 "record_id", "uuid",
                 "The Pain Point (find it with `context_strategy_list_pain_points`) or Risk (`risk_management_list_risks`).",
                 required=True,
             ),
             _body("step_id", "uuid", "A step of the proposal; left out, the link is to the whole proposal.")],
        ),
        _tool(
            "adopt_workflow",
            "Makes an active proposal the current workflow, optionally archiving the current workflow it replaces. Read "
            "`workflow_capture_preview_adopt` first. Where approval is required, adopting is an approval: through MCP it needs "
            "the project's and organisation's AI approval switches.",
            "POST", "/workflows/{workflow_id}/adopt",
            [_WORKFLOW, _ROW_VERSION, _body("archive_previous", "boolean", "Also archive the current workflow it replaces."),
             _body("comment", "string", "Why.")],
        ),
        _tool(
            "publish_workflow",
            "Publishes a project workflow to the organisation as a draft copy, or as a new version of an earlier copy. Read "
            "`workflow_capture_preview_publish` first and quote its `row_version`, `source` and any choices.",
            "POST", "/workflows/{workflow_id}/publish",
            [_WORKFLOW, _body("source", "string", "`active` or `draft`, as the preview offered.", required=True),
             _body("mode", "string", "`update` replaces the content of the earlier organisation copy; `new` makes a separate copy.", required=True),
             _body("row_version", "integer", "The source workflow's `row_version` from the preview.", required=True),
             _body("target_row_version", "integer", "The earlier organisation copy's `row_version`, for `update`."),
             _body("calls", "object", "For each call the preview lists, by step id: `organization` or `task`."),
             _body("removed_steps", "string", "`delete` or `keep` steps the earlier copy has that the source no longer does.")],
        ),
    ]


def build_mcp_tools(project_router_prefix: str) -> tuple[McpToolDefinition, ...]:
    """Every tool this module declares apart from its report tools.

    Args:
        project_router_prefix: The project router's mount prefix, e.g. `/api/v1/projects/{project_id}/modules/<key>`.

    Returns:
        The read tools first, then the writing, state and proposal tools, in declaration order.
    """
    relative = [*_reads(), *_writes(), *_process()]
    return tuple(replace(t, path_template=f"{project_router_prefix}{t.path_template}") for t in relative)
