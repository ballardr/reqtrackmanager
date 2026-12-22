"""
Module: modules.workflow_capture.mcp_tools

Declares Workflow Capture's MCP tools: read workflows, steps, versions and the records linked to them; check a workflow;
write a workflow's lanes, areas, stages, steps and flows as an outline; set a lane's actor; move a workflow between
states and start a revision of an approved one; copy a workflow, record what one replaces and link what it addresses; and publish. The
report tools (`report_mcp_tools`) are added in `module.py`.

Design decisions:
- A tool is a plain proxy to the endpoint the screen calls, so the route's Workflow Author or Approver rights, module and
  sub-component gates and audit event always apply. Tools are project-scoped: the organisation's own workflows have no
  MCP-safe path.
- **Approval stays a person's decision unless the project says otherwise.** Approving a workflow goes through
  `transition_workflow`; through MCP it also needs the project's and organisation's AI
  approval switches, and the audit event is marked "via MCP".
- **An Approved workflow is read-only.** Every writing tool of a workflow, its steps, lanes, areas, stages and flows is
  refused (409) until `start_revision` makes a draft revision; the message names it.
- A workflow has one set of steps. An AI writes it as an outline (steps nested under steps, lanes, areas, stages and
  explicit flows) and the BPMN and service blueprint views draw the same steps; a person arranges the drawing on screen.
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
_LANE = _path("lane_id", "The lane, one of the `lanes` of the workflow.")
_AREA = _path("area_id", "The area, one of the `areas` of the workflow.")
_STAGE = _path("stage_id", "The stage, one of the `stages` of the workflow.")
_STEP = _path("step_id", "The step.")
_FLOW = _path("flow_id", "The flow, one of the `flows` of the workflow.")
_ROW_VERSION = _body(
    "row_version", "integer", "The record's `row_version` as last read (409 when another change came first).", required=True,
)
_INCLUDE_ARCHIVED = _query("include_archived", "boolean", "Also list withdrawn and abandoned workflows.")
_SEARCH = _query("search", "string", "Text matched against the code, name and description.")
_VIEW = _query(
    "view", "string",
    "While a revision of an approved workflow is pending: `draft` for the revision, `approved` for the version still "
    "served (what readers and calling workflows see).",
)
_DELETE_LINKS = _query(
    "delete_links", "boolean", "Delete the record even when it has links or comments (they are deleted with it).",
)
_RECORD_TYPE = _query("record_type", "string", "Only records of this type, for example `pain_point`.")

_WORKFLOW_FIELDS = [
    _body("title", "string", "The workflow's title."),
    _body("purpose", "string", "What the workflow is for, in Markdown."),
    _body("description", "string", "How the work is done, in Markdown."),
    _body("lane_label", "string", "What drawings write on a lane: `name`, `name_and_actor` or `actor`."),
    _body(
        "line_names", "string",
        "Where the service blueprint writes the names of its lines: `header` (the lane-name column), `right` (the right "
        "edge) or `hidden`.",
    ),
    _body(
        "connection_routing", "string",
        "How connections that share a side of a shape are drawn in the BPMN and service blueprint views: `merge` "
        "(they share a point and a stretch of line) or `separate` (each has its own point).",
    ),
    _body(
        "boundary_symbol", "string",
        "The mark of an error boundary event in the BPMN view: `cross` (default), `bolt` (the BPMN lightning bolt) or "
        "`exclamation`.",
    ),
    _body(
        "boundary_position", "string",
        "Where an error boundary event is drawn: `on_edge` (centred on the edge of its activity, default) or `outside` "
        "(wholly outside the edge).",
    ),
    _body(
        "default_failure_description", "string",
        "What happens to any failure not handled by a failure path, in Markdown; the flow check accepts it in place of a "
        "failure path on every activity.",
    ),
    _body("owner", "object", 'Who owns it: {"type": "user" | "org_group" | "project_group", "id": uuid}.'),
    _body(
        "workflow_type_id", "uuid",
        "The workflow's type: an `id` from `workflow_capture_list_workflow_types`. Required when the project requires a "
        "type at creation; an approved workflow's type is changed only in a revision. Null clears it on an update.",
        nullable=True,
    ),
]

_STEP_FIELDS = [
    _body("description", "string", "What happens in this step, in Markdown."),
    _body(
        "step_type", "string",
        "The step's type, for example `task`, `user_task`, `event`, `exclusive_gateway`. An event is one type: it is drawn "
        "as a start, intermediate or end event from its connections (read `event_look` on the step).",
    ),
    _body(
        "flow_role", "string",
        "For an event only: `automatic` (default; the order decides), `start` (the flow begins here, a further entry of the "
        "process) or `end` (the flow ends here, wherever the event is in the outline).",
    ),
    _body(
        "trigger", "string",
        "For an event only: what it waits for or what causes it, `none` (default), `message` (a message or input), `timer` "
        "or `condition`. It is a marker inside the event's symbol; the event is still drawn as a start, intermediate or "
        "end event from its connections. A timer or a condition on an event that ends the flow is a flow check warning. "
        "Changing the step to another type clears it.",
    ),
    _body(
        "trigger_detail", "string",
        "What the event waits for in words, such as the message, `3 days` or the condition; needs a `trigger` other than "
        "`none`.",
    ),
    _body(
        "lane_id", "uuid",
        "The lane the step is in; left out, the step continues the previous step's lane (a new step's first one has none).",
    ),
    _body("stage_id", "uuid", "The stage the step is in; left out, the step continues the previous step's stage."),
    _body("called_workflow_id", "uuid", "The workflow this step calls; find candidates with `workflow_capture_list_call_targets`."),
]

_STEP_PLACE = [
    _body("parent_step_id", "uuid", "The step it is nested under; left out, the top level."),
    _body("position", "integer", "Where it is among its siblings, from 0."),
]


def _tool(
    name: str, description: str, method: Literal["GET", "POST", "PUT", "DELETE"], path: str, params: list[dict],
    *, replaces: bool = False,
) -> McpToolDefinition:
    """A tool whose path is relative to the project router; `build_mcp_tools` puts the router's prefix in front.
    `replaces` marks a PUT that sets the stored values from its arguments, so an omitted one returns to its default."""
    return McpToolDefinition(
        name=name, description=description, method=method, path_template=path, params=[_PROJECT, *params], replaces=replaces,
    )


def _reads() -> list[McpToolDefinition]:
    """The read tools."""
    return [
        _tool(
            "list_workflows",
            "Lists the project's workflows (code, title, status, owner, counts). Archived and withdrawn ones only on request.",
            "GET", "/workflows",
            [
                _INCLUDE_ARCHIVED, _SEARCH,
                _query(
                    "status", "string",
                    "Only workflows in this state: draft, under_review, approved or withdrawn. An approved workflow with a "
                    "pending revision counts as approved.",
                ),
                _query("type", "string", "Only workflows of the workflow type with this name (as `workflow_capture_list_workflow_types` names it)."),
            ],
        ),
        _tool(
            "list_workflow_types",
            "Lists the project's workflow types (Data flow, User interaction, ...) with what each means. Use an `id` as "
            "`workflow_type_id` when creating or editing a workflow. A disabled type is listed but cannot be chosen.",
            "GET", "/workflow-types", [],
        ),
        _tool(
            "get_workflow",
            "One workflow with its lanes, areas, stages, steps (in outline order, each with where it sits) and flows, its state and the "
            "moves you may make.",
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
            "The flow check of a workflow: the errors that would stop it being submitted or approved (a step with no way out, "
            "an activity with no failure path and no default failure mode, an unreachable step) and the warnings. Changes nothing.",
            "GET", "/workflows/{workflow_id}/check", [_WORKFLOW, _VIEW],
        ),
        _tool(
            "list_versions",
            "Lists the kept versions of a workflow, newest first. `is_served` marks the approved version that is still served "
            "while a revision is pending; with no revision pending nothing is marked, and the workflow itself is what readers see.",
            "GET", "/workflows/{workflow_id}/versions", [_WORKFLOW],
        ),
        _tool(
            "get_linked_records",
            "The records linked to a workflow or its steps that you may open (Pain Points, Requirements, Personas, Risks and "
            "others), with the step each is linked to and a count for each type.",
            "GET", "/workflows/{workflow_id}/linked-records", [_WORKFLOW, _RECORD_TYPE],
        ),
        _tool(
            "get_related_records",
            "The records linked to a source workflow and its steps, each marked with where this workflow already has an "
            "Addresses link to it. The source is `source_workflow_id`, else the first workflow this one replaces. Nothing "
            "is linked on your behalf.",
            "GET", "/workflows/{workflow_id}/related-records",
            [_WORKFLOW, _query("source_workflow_id", "uuid", "The workflow whose links are listed."), _RECORD_TYPE],
        ),
        _tool(
            "get_actor_options",
            "The records a lane may name as its actor: Personas, Stakeholders, Stakeholder groups and architecture elements.",
            "GET", "/workflows/{workflow_id}/actor-options", [_WORKFLOW],
        ),
        _tool(
            "list_call_targets",
            "The workflows any step of this workflow may call (its `called_workflow_id`; the list is the same for every step): "
            "code, title, the state callers see "
            "(an approved workflow with a revision pending reads approved) and where each lives. Use before setting "
            "`called_workflow_id` on `workflow_capture_add_step` or `workflow_capture_update_step`.",
            "GET", "/workflows/{workflow_id}/call-targets", [_WORKFLOW],
        ),
        _tool(
            "preview_publish",
            "What publishing a project workflow to the organisation would copy and need a choice for (calls to project "
            "workflows, project actors, an earlier copy). Writes nothing.",
            "GET", "/workflows/{workflow_id}/publish",
            [_WORKFLOW, _query("source", "string", "Which content to publish: `approved` (the approved version) or `draft`.")],
        ),
    ]


def _writes() -> list[McpToolDefinition]:
    """The tools that write a workflow's content."""
    return [
        _tool(
            "create_workflow",
            "Creates a workflow in Draft with no owner unless `owner` is given. Add its lanes next, then its steps and flows.",
            "POST", "/workflows",
            [{**_WORKFLOW_FIELDS[0], "required": True}, *_WORKFLOW_FIELDS[1:]],
        ),
        _tool(
            "update_workflow",
            "Edits a workflow's text, lane labels, default failure mode or owner. An approved workflow is "
            "refused: call `workflow_capture_start_revision` first, and the revision is served only after it is approved.",
            "PUT", "/workflows/{workflow_id}",
            [_WORKFLOW, _ROW_VERSION, *_WORKFLOW_FIELDS, _body(
                "default_failure_step_id", "uuid", "The step that handles failures not handled otherwise.",
            )],
        ),
        _tool(
            "delete_workflow",
            "Deletes a draft workflow with its steps. Withdraw an approved one with `workflow_capture_transition_workflow`.",
            "DELETE", "/workflows/{workflow_id}", [_WORKFLOW, _DELETE_LINKS],
        ),
        _tool(
            "add_lane",
            "Adds a lane (a role, team or system that does the work) or a pool to the workflow. A lane may sit in a pool "
            "and in an area (a band of a service blueprint).",
            "POST", "/workflows/{workflow_id}/lanes",
            [_WORKFLOW, _body("name", "string", "The lane's name.", required=True),
             _body("kind", "string", "`lane` (the default) or `pool`."),
             _body("pool_id", "uuid", "The pool a lane is in."), _body("area_id", "uuid", "The area a lane is in.")],
        ),
        _tool(
            "update_lane", "Renames, moves or reorders a lane.", "PUT", "/workflows/{workflow_id}/lanes/{lane_id}",
            [_WORKFLOW, _LANE, _body("name", "string", "The new name."),
             _body("pool_id", "uuid", "The pool it is in; null clears it.", nullable=True),
             _body("area_id", "uuid", "The area it is in; null clears it.", nullable=True),
             _body("position", "integer", "Where it comes, from 0.")],
        ),
        _tool(
            "set_lane_actor",
            "Names the Persona, Stakeholder, Stakeholder Group or architecture element a lane stands for, or clears it. The "
            "workflow is linked to each record its lanes name. Find candidates with `workflow_capture_get_actor_options`.",
            "PUT", "/workflows/{workflow_id}/lanes/{lane_id}/actor",
            [_WORKFLOW, _LANE,
             _body(
                 "actor", "object",
                 '{"type": "persona" | "stakeholder" | "stakeholder_group" | "architecture_element", "id": uuid}; null clears it.',
                 required=True, nullable=True,
             )],
        ),
        _tool(
            "delete_lane", "Deletes a lane, or a pool (a lane of kind `pool`) with the lanes in it; its steps stay and continue the lane before it.",
            "DELETE",
            "/workflows/{workflow_id}/lanes/{lane_id}", [_WORKFLOW, _LANE],
        ),
        _tool(
            "add_area",
            "Adds an area (a horizontal band of a service blueprint, such as Customer actions) that lanes can sit in.",
            "POST", "/workflows/{workflow_id}/areas",
            [_WORKFLOW, _body("name", "string", "The area's name.", required=True),
             _body("line_above", "boolean", "Draw a line above the area."),
             _body("line_label", "string", "The line's label, for example `Line of visibility`.")],
        ),
        _tool(
            "add_standard_areas", "Adds the five standard service blueprint areas the workflow does not have.", "POST",
            "/workflows/{workflow_id}/areas/standard", [_WORKFLOW],
        ),
        _tool(
            "update_area", "Renames, reorders or changes the line above an area.", "PUT",
            "/workflows/{workflow_id}/areas/{area_id}",
            [_WORKFLOW, _AREA, _body("name", "string", "The new name."), _body("line_above", "boolean", "Draw a line above."),
             _body("line_label", "string", "The line's label."), _body("position", "integer", "Where it comes, from 0.")],
        ),
        _tool(
            "delete_area", "Deletes an area; its lanes stay and lose the area.", "DELETE",
            "/workflows/{workflow_id}/areas/{area_id}", [_WORKFLOW, _AREA],
        ),
        _tool(
            "add_stage", "Adds a stage (a named section of the workflow, shown as a column of a service blueprint) to the workflow.", "POST",
            "/workflows/{workflow_id}/stages",
            [_WORKFLOW, _body("name", "string", "The stage's name.", required=True)],
        ),
        _tool(
            "update_stage", "Renames or moves a stage.", "PUT", "/workflows/{workflow_id}/stages/{stage_id}",
            [_WORKFLOW, _STAGE, _body("name", "string", "The new name."), _body("position", "integer", "Where it comes, from 0.")],
        ),
        _tool(
            "delete_stage", "Deletes a stage; its steps stay and continue the stage before it.", "DELETE",
            "/workflows/{workflow_id}/stages/{stage_id}", [_WORKFLOW, _STAGE],
        ),
        _tool(
            "add_step",
            "Adds a step to the workflow: last at the top level, or under `parent_step_id`, or at `position`. A step that "
            "sets no lane or stage continues the previous step's. Consecutive steps are connected in order, except that the "
            "order makes no connection into a step that an explicit sequence connection already enters (a loop or branch "
            "target) or out of a step that has an explicit outgoing one: connect those with `connections` or "
            "`workflow_capture_add_flow`, and read `workflow_capture_check_workflow` after inserting before such a step. A "
            "process is entered at its first step and left at its last, or at an event whose `flow_role` is "
            "`start` or `end`; an activity needs a failure path or the workflow a default failure mode. To add a step to "
            "the flow, put it right after the step it follows "
            "(`after_step_id`): the order then connects it to that step and to the one after it. Name a connection "
            "in `connections` where the order cannot make it (a branch from a gateway, a failure path, a message); the "
            "step and its connections are stored together or not at all. An `after_step_id` naming an event whose `flow_role` "
            "is `end` is refused unless a connection reaches the step; a step added by `position` or at the end is placed "
            "where asked and the flow check reports it if nothing reaches it.",
            "POST", "/workflows/{workflow_id}/steps",
            [_WORKFLOW, _body("name", "string", "The step's name.", required=True), *_STEP_PLACE,
             _body("after_step_id", "uuid", "Put the step right after this one, at its level (after the whole group of its child steps)."),
             _body("connections", "array",
                   "Connections to make with the step, each {step_id, direction (`from`: step_id leads to the new step; "
                   "`to`: the new step leads to step_id), flow_kind (`sequence`, `failure`, `message`, `association`; "
                   "default `sequence`), label (a gateway's condition)}."),
             *_STEP_FIELDS],
        ),
        _tool(
            "update_step", "Edits a step's text, type, flow role, lane, stage or call. Move it with `workflow_capture_move_step`.", "PUT",
            "/steps/{step_id}", [_STEP, _ROW_VERSION, _body("name", "string", "The new name."), *_STEP_FIELDS],
        ),
        _tool(
            "move_step",
            "Moves a step in the outline, with its children. Its links, comments and tags stay with it; a lane or stage it "
            "does not set itself is now the one it continues from its new place.",
            "PUT", "/steps/{step_id}/move",
            [_STEP, _body("parent_step_id", "uuid", "The step to nest it under; null for the top level.", nullable=True),
             _body("position", "integer", "Where it is among its new siblings, from 0."),
             _body("after_step_id", "uuid", "Put it right after this step, at its level (after the whole group of its child steps).")],
        ),
        _tool(
            "delete_step",
            "Deletes a step. Its code is never reused. Its children move up one level unless `children` is `delete`.",
            "DELETE", "/steps/{step_id}",
            [_STEP, _DELETE_LINKS, _query("children", "string", "`move_up` (the default) or `delete`.")],
        ),
        _tool(
            "add_flow",
            "Connects two steps explicitly, for what the outline order does not say (a branch, a loop, a failure path). A "
            "`sequence` flow is the order of work, `message` crosses pools, `association` ties a note or data object, and "
            "`failure` leaves an activity for what happens when it fails.",
            "POST", "/workflows/{workflow_id}/flows",
            [_WORKFLOW, _body("source_step_id", "uuid", "The step the flow leaves.", required=True),
             _body("target_step_id", "uuid", "The step the flow reaches.", required=True),
             _body("flow_kind", "string", "`sequence` (the default), `message`, `association` or `failure`."),
             _body("label", "string", "A short label, for example the condition of a branch.")],
        ),
        _tool(
            "update_flow", "Changes a flow's ends, kind or label.", "PUT",
            "/workflows/{workflow_id}/flows/{flow_id}",
            [_WORKFLOW, _FLOW, _body("source_step_id", "uuid", "The step the flow leaves."),
             _body("target_step_id", "uuid", "The step the flow reaches."), _body("flow_kind", "string", "The flow's kind."),
             _body("label", "string", "The label.")],
        ),
        _tool(
            "delete_flow", "Removes a flow.", "DELETE", "/workflows/{workflow_id}/flows/{flow_id}",
            [_WORKFLOW, _FLOW],
        ),
        _tool(
            "set_views",
            "Chooses which of the three views (`outline`, `bpmn`, `blueprint`) the workflow hides; at least one stays visible "
            "and the steps are the same whichever are shown. Hidden views are left out of downloads and report pictures.",
            "PUT", "/workflows/{workflow_id}/views",
            [_WORKFLOW, _body("hidden_views", "array", "The views to hide, for example [\"blueprint\"]; an empty list shows all.")],
            replaces=True,
        ),
        _tool(
            "preview_bpmn_import",
            "Reads a BPMN 2.0 file (the text of the XML) and says what importing it would make: the pools, lanes, steps and "
            "connections, what it drops (event definitions, vendor extensions, calls to other processes) and what the order "
            "implies. Writes nothing.",
            "POST", "/workflows/import-bpmn/preview",
            [_body("xml", "string", "The BPMN 2.0 document, at most 1 MB.", required=True),
             _body("title", "string", "The new workflow's title; the file's own name for the process by default.")],
        ),
        _tool(
            "import_bpmn",
            "Makes a new draft workflow from a BPMN 2.0 file, owned by the caller. Read `workflow_capture_preview_bpmn_import` first; "
            "positions on the drawing are not kept, the workflow is laid out again.",
            "POST", "/workflows/import-bpmn",
            [_body("xml", "string", "The BPMN 2.0 document, at most 1 MB.", required=True),
             _body("title", "string", "The new workflow's title; the file's own name for the process by default.")],
        ),
    ]


def _process() -> list[McpToolDefinition]:
    """The tools that move a workflow between states and publish."""
    return [
        _tool(
            "transition_workflow",
            "Moves a workflow to `draft`, `under_review` or `approved`; `get_workflow` lists the moves you may make. To archive a "
            "workflow use `workflow_capture_archive_workflow`. "
            "Submitting and approving run the flow check and refuse errors. Only an approver may approve; a project may skip "
            "the review step, so a draft can be approved directly. Through MCP, approving also needs the project's and "
            "organisation's AI approval switches (otherwise ask a person to approve on screen). Approving also withdraws the "
            "workflows it replaces; `archive_outcomes` in the response says what happened to each. To change an approved "
            "workflow use `workflow_capture_start_revision`.",
            "POST", "/workflows/{workflow_id}/transition",
            [_WORKFLOW, _body("to", "string", "The state to move to.", required=True), _ROW_VERSION,
             _body("comment", "string", "Why; required when returning someone else's submission to draft.")],
        ),
        _tool(
            "start_revision",
            "Starts a draft revision of an approved workflow, which is read-only until then. The approved version keeps "
            "being served until the revision is approved. Refused (409) for a workflow that is not approved.",
            "POST", "/workflows/{workflow_id}/start-revision", [_WORKFLOW, _ROW_VERSION],
        ),
        _tool(
            "archive_workflow",
            "Archives a workflow so the default lists, pickers and reports leave it out. An approved workflow is withdrawn "
            "with the reason Archived; any other only gets the archive flag. Refused (409) while another workflow calls it.",
            "POST", "/workflows/{workflow_id}/archive", [_WORKFLOW, _ROW_VERSION],
        ),
        _tool(
            "unarchive_workflow",
            "Restores an archived workflow. One withdrawn by archiving is reinstated, inside the reinstate window.",
            "POST", "/workflows/{workflow_id}/unarchive", [_WORKFLOW, _ROW_VERSION],
        ),
        _tool(
            "save_version", "Keeps a version of the workflow as it stands.", "POST", "/workflows/{workflow_id}/versions",
            [_WORKFLOW, _body("comment", "string", "What this version records.")],
        ),
        _tool(
            "copy_workflow",
            "Makes a draft workflow that starts as a copy of another workflow's lanes, areas, stages and steps (fresh step "
            "codes; links and comments are not copied, tags and places are). With `replaces`, the copy also replaces the "
            "source: approving the copy archives the source. Then link what it addresses with `workflow_capture_link_addresses`.",
            "POST", "/workflows/copy",
            [_body("source_workflow_id", "uuid", "The workflow to copy.", required=True),
             _body("title", "string", "The copy's title; by default the source's with \" (copy)\"."),
             _body("source", "string", "Which content to copy: `approved` (the approved version, the default) or `draft`."),
             _body("replaces", "boolean", "Also record that the copy replaces the source (the same project only).")],
        ),
        _tool(
            "supersede_workflow",
            "Records that this workflow replaces another workflow of the project. Approving this workflow then takes the "
            "replaced one out of use (an approved one is withdrawn with the reason Superseded, any other archived); when this one is "
            "already approved this happens at once. The response's "
            "`archive_outcomes` says whether it was archived and, if not, why (for example another workflow calls it).",
            "POST", "/workflows/{workflow_id}/supersede",
            [
                _WORKFLOW,
                _body(
                    "replaced_workflow_id", "uuid",
                    "The workflow this one replaces; an `id` from `workflow_capture_list_workflows`.", required=True,
                ),
            ],
        ),
        _tool(
            "link_addresses",
            "Records that a workflow, or one of its steps, addresses a Pain Point or a Risk. Only link what the workflow "
            "really addresses; the comparison report states what was recorded and no more.",
            "POST", "/workflows/{workflow_id}/addresses",
            [_WORKFLOW, _body("record_type", "string", "`pain_point` or `risk`.", required=True),
             _body(
                 "record_id", "uuid",
                 "The Pain Point (find it with `context_strategy_list_pain_points`) or Risk (`risk_management_list_risks`).",
                 required=True,
             ),
             _body("step_id", "uuid", "A step of the workflow; left out, the link is to the whole workflow.")],
        ),
        _tool(
            "publish_workflow",
            "Publishes a project workflow to the organisation as a draft copy, or as a new version of an earlier copy. Read "
            "`workflow_capture_preview_publish` first and quote its `row_version`, `source` and any choices. The copy belongs "
            "to the project's organisation; read it with `workflow_capture_get_workflow` through any project of that "
            "organisation.",
            "POST", "/workflows/{workflow_id}/publish",
            [_WORKFLOW, _body("source", "string", "`approved` or `draft`, as the preview offered.", required=True),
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
        The read tools first, then the writing and state tools, in declaration order.
    """
    relative = [*_reads(), *_writes(), *_process()]
    return tuple(replace(t, path_template=f"{project_router_prefix}{t.path_template}") for t in relative)
