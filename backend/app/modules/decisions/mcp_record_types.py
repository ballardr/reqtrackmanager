"""
Module: modules.decisions.mcp_record_types

Declares how the generic record tools (`list_records`, `get_record`, `create_record`, `update_record`,
`transition_record`) reach the decisions module's record types, by naming tools the module already declares.

Each declaration is a `McpRecordType` over those tools, so the route's own rights, locks and approval gates apply
unchanged. A type with no entry here (or an operation left out of one) is reached only through its typed tools.
"""

from __future__ import annotations

from collections.abc import Mapping

from app.modules.decisions.comparisons.mcp_tools import COMPARISON_RECORD_TYPE
from app.modules.decisions.service import COMPARISON_ARTEFACT_TYPE
from app.modules.registry import McpRecordType

MCP_RECORD_TYPES: Mapping[str, McpRecordType] = {
    COMPARISON_ARTEFACT_TYPE: COMPARISON_RECORD_TYPE,
    "decision": McpRecordType(
        label="Decision",
        summary="A recorded decision with its statement, rationale and consequences.",
        list_tool="list_decisions", get_tool="get_decision",
        create_tool="create_decision",
        update_tool="update_decision",
        moves={
            "propose": "propose_decision",
            "submit_for_review": "submit_decision_for_review",
            "approve": "approve_decision",
            "reject": "reject_decision",
        },
        list_comments_tool="list_decision_comments", add_comment_tool="add_decision_comment",
        retire_typed_tools=True,
    ),
}
