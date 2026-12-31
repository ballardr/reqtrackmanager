"""
Module: modules.product_feedback.mcp_families

Declares which generic MCP tool families reach the product_feedback module's typed tools: the parts of an enhancement
request, its settings and scoring schemes, its channel vocabulary, and the tools that stay typed with their reasons.

The declarations name tools the module already declares, so every route's rights apply unchanged
(`registry.McpPart`, `McpSetting`, `McpVocabulary`, `ModuleDefinition.mcp_kept_typed`).
"""

from __future__ import annotations

from collections.abc import Mapping

from app.modules.registry import McpPart, McpSetting, McpVocabulary

MCP_PARTS: Mapping[str, Mapping[str, McpPart]] = {
    "enhancement_request": {
        "reference": McpPart(
            label="Reference", summary="A reference from the request to a record in another system.",
            list_tool="list_request_references", create_tool="add_request_reference",
            update_tool="update_request_reference", delete_tool="remove_request_reference",
            retire_typed_tools=True,
        ),
        "version": McpPart(label="Version", summary="A prior version of the request.", list_tool="list_request_versions", retire_typed_tools=True),
        "merge": McpPart(label="Merge", summary="A request merged into this one.", list_tool="list_request_merges", retire_typed_tools=True),
    },
}

MCP_SETTINGS: Mapping[str, McpSetting] = {
    "feedback_settings": McpSetting(
        label="Feedback settings", summary="How a project handles enhancement requests.", get_tool="get_feedback_settings",
        retire_typed_tools=True,
    ),
    "request_scoring_scheme": McpSetting(
        label="Request scoring scheme", summary="How a project scores enhancement requests.",
        get_tool="get_request_scoring_scheme",
        retire_typed_tools=True,
    ),
    "inbox_scoring_scheme": McpSetting(
        label="Inbox scoring scheme", summary="How an organisation scores requests in its inbox.",
        get_tool="get_inbox_scoring_scheme",
        retire_typed_tools=True,
    ),
}

MCP_VOCABULARIES: Mapping[str, McpVocabulary] = {
    "request_channels": McpVocabulary(
        label="Request channels", summary="The channels requests arrive through.", list_tool="list_request_channels",
        retire_typed_tools=True,
    ),
}

MCP_KEPT_TYPED: Mapping[str, tuple[str, ...]] = {
    "Close-the-loop and demand reads of one request or the project's open loops, with result shapes of their own.": (
        "get_request_demand", "get_request_close_the_loop", "list_open_loops",
    ),
    "An action on the requesters of a request (their channel, informing them) with its own effects.": (
        "mark_requesters_informed", "set_requester_channel",
    ),
    "The organisation inbox, whose requests belong to no project yet and are not a registered record type, and the "
    "move of one into a project.": (
        "list_inbox_requests", "create_inbox_request", "move_inbox_request_to_project",
    ),
}
