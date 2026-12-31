"""
Module: modules.traceability.mcp_record_types

Declares how the generic record tools (`list_records`, `get_record`, `create_record`, `update_record`,
`transition_record`) reach the traceability module's record types, by naming tools the module already declares.

Each declaration is a `McpRecordType` over those tools, so the route's own rights, locks and approval gates apply
unchanged. A type with no entry here (or an operation left out of one) is reached only through its typed tools.
"""

from __future__ import annotations

from collections.abc import Mapping

from app.modules.registry import McpRecordType

MCP_RECORD_TYPES: Mapping[str, McpRecordType] = {
    "traceability_exception": McpRecordType(
        label="Traceability exception",
        summary="An agreed exception to a traceability rule for one record.",
        list_tool="list_traceability_exceptions",
        create_tool="request_traceability_exception",
        list_comments_tool="list_traceability_exception_comments", add_comment_tool="add_traceability_exception_comment",
        retire_typed_tools=True,
    ),
}
