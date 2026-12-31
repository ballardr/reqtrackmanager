"""
Module: modules.risk_management.mcp_record_types

Declares how the generic record tools (`list_records`, `get_record`, `create_record`, `update_record`,
`transition_record`) reach the risk_management module's record types, by naming tools the module already declares.

Each declaration is a `McpRecordType` over those tools, so the route's own rights, locks and approval gates apply
unchanged. A type with no entry here (or an operation left out of one) is reached only through its typed tools.
"""

from __future__ import annotations

from collections.abc import Mapping

from app.modules.registry import McpRecordType

MCP_RECORD_TYPES: Mapping[str, McpRecordType] = {
    "risk": McpRecordType(
        label="Risk",
        summary="A risk with its assessment, treatment and reviews.",
        list_tool="list_risks", get_tool="get_risk",
        create_tool="create_risk",
        update_tool="update_risk",
        moves={"transition": "transition_risk"},
        list_comments_tool="list_risk_comments",
        add_comment_tool="add_risk_comment",
        retire_typed_tools=True,
    ),
}
