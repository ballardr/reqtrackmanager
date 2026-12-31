"""
Module: services.mcp_comment_tools

Builds the list-comments and add-comment tool declarations of a record type whose comments are served by a module route
of the shape `<record path>/comments` (a `GET` that lists and a `POST` taking `body`).

Responsibilities:
- `comment_tools`: the two declarations a module adds to its `mcp_tools`, named so a `McpRecordType` can set
  `list_comments_tool` and `add_comment_tool` to them and the generic `list_record_comments` and `add_record_comment`
  reach the type's thread.

Design decisions:
- One builder for the repeated shape, so a record type with a comment route needs a line, not two hand-written tools, and
  the descriptions and parameter text stay the same across modules.
- Each tool is a verified proxy of the module's route, so the route's own view right, authorship and notification rules
  apply unchanged.

Dependencies: `app.modules.registry` (`McpToolDefinition`), `services.mcp_core_declare`.
"""

from __future__ import annotations

from app.modules.registry import McpToolDefinition
from app.services.mcp_core_declare import body_param, path_param


def comment_tools(*, noun: str, label: str, record_path: str, id_param: str) -> tuple[McpToolDefinition, McpToolDefinition]:
    """The declarations that list and add the comments of one record type.

    Args:
        noun: The record type's name in the tool names, lower case with underscores (`pain_point` gives
            `list_pain_point_comments` and `add_pain_point_comment`).
        label: How the record reads in a description, for example `Pain Point`.
        record_path: The route of one record without the trailing `/comments`, with the project and record identifiers as
            `{project_id}` and `{<id_param>}` placeholders.
        id_param: The record identifier's placeholder name in `record_path`.

    Returns:
        `(list tool, add tool)`.
    """
    scope = path_param("project_id", f"The project that holds the {label}.")
    record = path_param(id_param, f"The {label}'s UUID (from `list_records` or `get_record_by_code`).")
    return (
        McpToolDefinition(
            name=f"list_{noun}_comments", description=f"Lists the comments on a {label}.", method="GET",
            path_template=f"{record_path}/comments", params=[scope, record],
        ),
        McpToolDefinition(
            name=f"add_{noun}_comment", description=f"Adds a comment to a {label}'s discussion.", method="POST",
            path_template=f"{record_path}/comments",
            params=[scope, record, body_param("body", "string", "The comment text, in Markdown.", required=True)],
        ),
    )
