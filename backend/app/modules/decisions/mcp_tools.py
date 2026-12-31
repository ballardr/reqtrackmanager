"""
Module: modules.decisions.mcp_tools

The MCP tools that author a Decision: create a draft, edit it and move it forward to Under review. Approval and
rejection stay with `module.py`'s gated tools, and a Decision is never approved here.

Each tool is a declaration over an existing route (`project_router/core.py`, `project_router/workflow.py`), so the route's
own rights apply: any member with the module can create, the owner or an editor can edit and move a draft forward, and the
route refuses an edit to an approved or superseded Decision. Text fields are Markdown.
"""

from __future__ import annotations

from app.modules.registry import McpToolDefinition

_PREFIX = "/api/v1/projects/{project_id}/modules/decisions"


def _path(name: str, description: str) -> dict:
    return {"name": name, "type": "uuid", "required": True, "in": "path", "description": description}


def _body(name: str, type_: str, description: str, *, required: bool = False, nullable: bool = False) -> dict:
    return {"name": name, "type": type_, "required": required, "in": "body", "description": description, "nullable": nullable}


def _principal(name: str, what: str, *, required: bool = False) -> dict:
    return _body(
        name, "object",
        f'Who {what}: {{"type": "user" | "org_group" | "project_group", "id": uuid}}. Find the values with `find_assignees`.',
        required=required,
    )


_PROJECT = _path("project_id", "The project.")
_DECISION = _path("decision_id", "The Decision.")

#: Fields shared by create and update. A Decision needs a title, a statement and a type.
_CONTENT = [
    _body("title", "string", "Short title.", required=True),
    _body("decision_statement", "string", "What was decided, in Markdown.", required=True),
    _body("decision_type_id", "uuid", "The Decision Type. Find it with `decisions_list_decision_types`.", required=True),
    _body("decision_date", "date", "The date the decision was made (YYYY-MM-DD).", nullable=True),
    _principal("decision_maker", "makes the decision"),
    _principal("owner", "owns the Decision (defaults to the caller when creating)"),
    _body("context", "string", "The situation that called for the decision, in Markdown."),
    _body("options_considered", "string", "The options that were weighed, in Markdown."),
    _body("chosen_option", "string", "The option chosen, in Markdown."),
    _body("rationale", "string", "Why the option was chosen, in Markdown."),
    _body("consequences", "string", "What follows from the decision, in Markdown."),
    _body("assumptions", "string", "Assumptions the decision relies on, in Markdown."),
    _body("constraints", "string", "Constraints that applied, in Markdown."),
    _body("document", "string", "The long-form record, in Markdown."),
]

AUTHORING_TOOLS: tuple[McpToolDefinition, ...] = (
    McpToolDefinition(
        name="create_decision",
        description="Creates a Decision in Draft status. Move it forward with `decisions_submit_decision_for_review`.",
        method="POST", path_template=_PREFIX, params=[_PROJECT, *_CONTENT],
    ),
    McpToolDefinition(
        name="update_decision",
        description=(
            "Edits a Decision's content. Refused once the Decision is Approved or Withdrawn; create a new Decision "
            "that supersedes it instead."
        ),
        method="PUT", merge=True, path_template=f"{_PREFIX}/{{decision_id}}", params=[_PROJECT, _DECISION, *_CONTENT],
    ),
    McpToolDefinition(
        name="propose_decision",
        description=(
            "Moves a Draft Decision to Under review, ready for an approver to decide it (the same move as "
            "`decisions_submit_decision_for_review`). The owner or a Decision role holder may do it."
        ),
        method="POST", path_template=f"{_PREFIX}/{{decision_id}}/propose", params=[_PROJECT, _DECISION],
    ),
    McpToolDefinition(
        name="submit_decision_for_review",
        description=(
            "Moves a Draft Decision to Under review, where an approver can decide it. Approval is a separate step "
            "(`decisions_approve_decision`)."
        ),
        method="POST", path_template=f"{_PREFIX}/{{decision_id}}/submit-for-review", params=[_PROJECT, _DECISION],
    ),
)
