"""
Module: modules.product_feedback.mcp_record_types

Declares how the generic record tools (`list_records`, `get_record`, `create_record`, `update_record`,
`transition_record`) reach the product_feedback module's record types, by naming tools the module already declares.

Each declaration is a `McpRecordType` over those tools, so the route's own rights, locks and approval gates apply
unchanged. A type with no entry here (or an operation left out of one) is reached only through its typed tools.
"""

from __future__ import annotations

from collections.abc import Mapping

from app.modules.registry import McpRecordType

MCP_RECORD_TYPES: Mapping[str, McpRecordType] = {
    "enhancement_request": McpRecordType(
        label="Enhancement request",
        summary="A request for a change to the product, with its demand and status.",
        list_tool="list_requests", get_tool="get_request",
        create_tool="create_request",
        update_tool="update_request",
        moves={"transition": "transition_request", "merge": "merge_request", "unmerge": "unmerge_request"},
        list_comments_tool="list_request_comments",
        add_comment_tool="add_request_comment",
        retire_typed_tools=True,
    ),
}
