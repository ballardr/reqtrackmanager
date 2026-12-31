"""
Module: modules.context_strategy.mcp_record_types

Declares how the generic record tools (`list_records`, `get_record`, `create_record`, `update_record`,
`transition_record`) reach the context_strategy module's record types, by naming tools the module already declares.

Each declaration is a `McpRecordType` over those tools, so the route's own rights, locks and approval gates apply
unchanged. A type with no entry here (or an operation left out of one) is reached only through its typed tools.
"""

from __future__ import annotations

from collections.abc import Mapping

from app.modules.registry import McpRecordType

MCP_RECORD_TYPES: Mapping[str, McpRecordType] = {
    "strategy": McpRecordType(
        label="Strategy",
        summary="A strategy or future state of the organisation or a project.",
        list_tool="list_strategies", get_tool="get_strategy",
        create_tool="create_strategy",
        update_tool="update_strategy",
        moves={
            "propose": "propose_strategy",
            "submit_for_review": "submit_strategy_for_review",
            "send_back": "send_strategy_back",
            "approve": "approve_strategy",
            "supersede": "supersede_strategy",
            "retire": "retire_strategy",
        },
        list_comments_tool="list_strategy_comments", add_comment_tool="add_strategy_comment",
        retire_typed_tools=True,
    ),
    "pain_point": McpRecordType(
        label="Pain point",
        summary="A problem that stakeholders experience, with its triage and scores.",
        list_tool="list_pain_points", get_tool="get_pain_point",
        create_tool="create_pain_point",
        update_tool="update_pain_point",
        moves={
            "accept": "accept_pain_point",
            "close": "close_pain_point",
            "reject": "reject_pain_point",
            "mark_duplicate": "mark_pain_point_duplicate",
        },
        list_comments_tool="list_pain_point_comments", add_comment_tool="add_pain_point_comment",
        retire_typed_tools=True,
    ),
    "guiding_principle": McpRecordType(
        label="Guiding principle",
        summary="A principle that guides decisions and design.",
        list_tool="list_guiding_principles", get_tool="get_guiding_principle",
        create_tool="create_guiding_principle",
        update_tool="update_guiding_principle",
        moves={
            "propose": "propose_guiding_principle",
            "send_back": "send_guiding_principle_back",
            "approve": "approve_guiding_principle",
            "retire": "retire_guiding_principle",
        },
        list_comments_tool="list_guiding_principle_comments", add_comment_tool="add_guiding_principle_comment",
        retire_typed_tools=True,
    ),
    "open_question": McpRecordType(
        label="Open question",
        summary="A question that needs an answer before work or a decision can go on.",
        list_tool="list_open_questions", get_tool="get_open_question",
        create_tool="create_open_question",
        update_tool="update_open_question",
        moves={
            "investigate": "investigate_open_question",
            "resolve": "resolve_open_question",
        },
        list_comments_tool="list_open_question_comments", add_comment_tool="add_open_question_comment",
        retire_typed_tools=True,
    ),
}
