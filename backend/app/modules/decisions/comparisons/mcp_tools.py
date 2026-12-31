"""
Module: modules.decisions.comparisons.mcp_tools

The MCP tools of an options comparison and how the generic record tools reach it.

Responsibilities:
- `COMPARISON_TOOLS`: one declaration per route: read, create, edit, move, and the types and files.
- `COMPARISON_RECORD_TYPE`, `COMPARISON_PARTS`, `COMPARISON_VOCABULARY`: the generic tools' view of them.

Design decisions:
- Each tool is a declaration over an existing route, so the route's rights, version lock and AI-approval gate apply.
- An edit and a move quote the `row_version` last read (409 when another change came first); an edit keeps each field left out.

Dependencies: `modules.registry`, `modules.decisions.mcp_tools` (the shared parameter helpers).
"""

from __future__ import annotations

from collections.abc import Mapping

from app.modules.decisions.mcp_tools import _PREFIX, _PROJECT, _body, _path, _principal
from app.modules.registry import McpPart, McpRecordType, McpToolDefinition, McpVocabulary

_LIST = f"{_PREFIX}/comparisons"
_ONE = f"{_LIST}/{{comparison_id}}"
_COMPARISON = _path("comparison_id", "The options comparison.")
_VERSION = _body(
    "row_version", "integer", "The comparison's `row_version` as last read (409 when another change came first).", required=True,
)
_REASON = _body("reason", "string", "Why, in Markdown. It is kept on the comparison and in its history.", required=True)
_TYPE = _body("comparison_type_id", "uuid", "The comparison type. Find it with `decisions_list_comparison_types`.", required=True)

_CONTENT = [
    _body("title", "string", "Short title.", required=True),
    _TYPE,
    _body("question", "string", "What has to be chosen, in Markdown.", nullable=True),
    _principal("owner", "owns the comparison (defaults to the caller when creating); the owner may edit and conclude it"),
    _body(
        "moderator", "object",
        'Who agrees independent scores; empty for the owner: {"type": "user" | "org_group" | "project_group", "id": uuid}.',
        nullable=True,
    ),
    _body("due_date", "date", "When the comparison is due (YYYY-MM-DD).", nullable=True),
]


def _query(name: str, type_: str, description: str) -> dict:
    return {"name": name, "type": type_, "required": False, "in": "query", "description": description}


def _move(name: str, action: str, description: str, *extra: dict) -> McpToolDefinition:
    """The tool of one move endpoint."""
    return McpToolDefinition(
        name=name, description=description, method="POST", path_template=f"{_ONE}/{action}",
        params=[_PROJECT, _COMPARISON, _VERSION, *extra],
    )


COMPARISON_TOOLS: tuple[McpToolDefinition, ...] = (
    McpToolDefinition(
        name="list_comparison_types",
        description=(
            "Lists the types an options comparison can take in a project (e.g. Solution selection, Tender evaluation). Each "
            "entry has `is_enabled`; offer only enabled types."
        ),
        method="GET", path_template=f"{_PREFIX}/comparison-types", params=[_PROJECT],
    ),
    McpToolDefinition(
        name="list_comparisons",
        description="Lists the options comparisons (MCA) in a project, ended ones left out unless asked for.",
        method="GET", path_template=_LIST,
        params=[
            _PROJECT, _query("search", "string", "Text in the code, title or question."),
            _query("comparison_type_id", "uuid", "Only this type."),
            _query("status", "string", "One of draft, in_progress, concluded, approved, withdrawn, abandoned."),
            _query("include_archived", "boolean", "Also Withdrawn and Abandoned comparisons."),
        ],
    ),
    McpToolDefinition(
        name="get_comparison", description="Fetches one options comparison: its question, status, conclusion and `row_version`.",
        method="GET", path_template=_ONE, params=[_PROJECT, _COMPARISON],
    ),
    McpToolDefinition(
        name="create_comparison",
        description="Creates an options comparison in Draft. Needs the Comparison Lead role or the matching permission.",
        method="POST", path_template=_LIST, params=[_PROJECT, *_CONTENT],
    ),
    McpToolDefinition(
        name="update_comparison",
        description=(
            "Edits an options comparison and its conclusion, keeping each field left out. Refused once it is Concluded or "
            "Approved; reopen it first."
        ),
        method="PUT", merge=True, path_template=_ONE,
        params=[
            _PROJECT, _COMPARISON, _VERSION, *_CONTENT,
            _body("summary", "string", "The result in words, in Markdown.", nullable=True),
            _body("recommendation", "string", "What is recommended, in Markdown.", nullable=True),
        ],
    ),
    _move("start_comparison", "start", "Moves a Draft options comparison to In progress."),
    _move(
        "conclude_comparison", "conclude",
        "Moves an options comparison from In progress to Concluded and locks its content. It approves nothing.",
    ),
    _move(
        "approve_comparison", "approve",
        "Approves a Concluded options comparison and everything in it; no Decision changes. Reached through MCP only when the "
        "project and its organisation both allow AI approvals.",
        _body("comment", "string", "A comment on the approval."),
    ),
    _move(
        "return_comparison", "return",
        "Returns a Concluded options comparison to In progress for more work, by an approver. Reached through MCP only when the "
        "project and its organisation both allow AI approvals.",
        _REASON,
    ),
    _move(
        "reopen_comparison", "reopen",
        "Reopens a Concluded or Approved options comparison because something changed; it then needs a new conclusion and "
        "approval. An Approved one needs AI approvals allowed.",
        _REASON,
    ),
    McpToolDefinition(
        name="list_comparison_files", description="Lists the files attached to an options comparison.",
        method="GET", path_template=f"{_ONE}/files", params=[_PROJECT, _COMPARISON],
    ),
)

COMPARISON_RECORD_TYPE = McpRecordType(
    label="Options comparison",
    summary="Options compared against evaluation criteria (MCA), kept as the evidence behind a decision.",
    list_tool="list_comparisons", get_tool="get_comparison", create_tool="create_comparison", update_tool="update_comparison",
    moves={
        "start": "start_comparison", "conclude": "conclude_comparison", "approve": "approve_comparison",
        "return": "return_comparison", "reopen": "reopen_comparison",
    },
    retire_typed_tools=True,
)

COMPARISON_PARTS: Mapping[str, McpPart] = {
    "file": McpPart(
        label="File", summary="A file attached to the options comparison.", list_tool="list_comparison_files",
        retire_typed_tools=True,
    ),
}

COMPARISON_VOCABULARY = McpVocabulary(
    label="Comparison types", summary="The kinds of options comparison a project offers.", list_tool="list_comparison_types",
    retire_typed_tools=True,
)
