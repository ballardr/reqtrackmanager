"""
Module: modules.stakeholders.mcp_record_types

Declares how the generic record tools (`list_records`, `get_record`, `create_record`, `update_record`,
`transition_record`) reach the stakeholders module's record types, by naming tools the module already declares.

Each declaration is a `McpRecordType` over those tools, so the route's own rights, locks and approval gates apply
unchanged. A type with no entry here (or an operation left out of one) is reached only through its typed tools.
"""

from __future__ import annotations

from collections.abc import Mapping

from app.modules.registry import McpRecordType

MCP_RECORD_TYPES: Mapping[str, McpRecordType] = {
    "stakeholder": McpRecordType(
        label="Stakeholder",
        summary="A person or group with an interest in the project.",
        list_tool="list_stakeholders", get_tool="get_stakeholder",
        create_tool="create_stakeholder",
        update_tool="update_stakeholder",
        moves={"activate": "activate_stakeholder", "retire": "retire_stakeholder"},
        list_comments_tool="list_stakeholder_comments", add_comment_tool="add_stakeholder_comment",
        retire_typed_tools=True,
    ),
    "persona": McpRecordType(
        label="Persona",
        summary="A representative user, described by goals and context.",
        list_tool="list_personas", get_tool="get_persona",
        create_tool="create_persona",
        update_tool="update_persona",
        moves={"activate": "activate_persona", "retire": "retire_persona"},
        list_comments_tool="list_persona_comments", add_comment_tool="add_persona_comment",
        retire_typed_tools=True,
    ),
    "stakeholder_need": McpRecordType(
        label="Stakeholder need",
        summary="What a stakeholder needs, independent of any solution.",
        list_tool="list_stakeholder_needs", get_tool="get_stakeholder_need",
        create_tool="create_stakeholder_need",
        update_tool="update_stakeholder_need",
        moves={"activate": "activate_stakeholder_need", "retire": "retire_stakeholder_need"},
        list_comments_tool="list_stakeholder_need_comments", add_comment_tool="add_stakeholder_need_comment",
        retire_typed_tools=True,
    ),
    "engagement": McpRecordType(
        label="Engagement",
        summary="A recorded interaction with stakeholders, such as an interview or workshop.",
        list_tool="list_engagements", get_tool="get_engagement",
        create_tool="create_engagement",
        update_tool="update_engagement",
        list_comments_tool="list_engagement_comments", add_comment_tool="add_engagement_comment",
        retire_typed_tools=True,
    ),
    "stakeholder_group": McpRecordType(
        label="Stakeholder group",
        summary="A named set of stakeholders.",
        list_tool="list_stakeholder_groups",
        create_tool="create_stakeholder_group",
        update_tool="update_stakeholder_group",
        retire_typed_tools=True,
    ),
    "research_finding": McpRecordType(
        label="Research finding",
        summary="A finding recorded from an engagement.",
        list_tool="list_research_findings",
        update_tool="update_research_finding",
        retire_typed_tools=True,
    ),
}
