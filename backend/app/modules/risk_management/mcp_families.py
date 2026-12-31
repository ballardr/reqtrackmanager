"""
Module: modules.risk_management.mcp_families

Declares which generic MCP tool families reach the risk_management module's typed tools: the parts of a risk, its type
vocabulary and scoring scheme.

The declarations name tools the module already declares, so every route's rights, locks and approval gates apply
unchanged (`registry.McpPart`, `McpSetting`, `McpVocabulary`).
"""

from __future__ import annotations

from collections.abc import Mapping

from app.modules.registry import McpPart, McpSetting, McpVocabulary

MCP_PARTS: Mapping[str, Mapping[str, McpPart]] = {
    "risk": {
        "treatment": McpPart(
            label="Treatment", summary="A record linked to the risk as a way of treating it, with its assessment.",
            list_tool="list_risk_treatments", update_tool="assess_risk_treatment",
            retire_typed_tools=True,
        ),
        "review": McpPart(
            label="Review", summary="A recorded review of the risk.",
            list_tool="list_risk_reviews", get_tool="get_risk_review", create_tool="record_risk_review",
            retire_typed_tools=True,
        ),
        "version": McpPart(label="Version", summary="A prior version of the risk.", list_tool="list_risk_versions", retire_typed_tools=True),
    },
}

MCP_SETTINGS: Mapping[str, McpSetting] = {
    "scoring_scheme": McpSetting(
        label="Risk scoring scheme", summary="How a risk's likelihood and impact combine into a score and a rating.",
        get_tool="get_risk_scoring_scheme",
        retire_typed_tools=True,
    ),
}

MCP_VOCABULARIES: Mapping[str, McpVocabulary] = {
    "risk_types": McpVocabulary(
        label="Risk types", summary="The kinds of risk a project offers.", list_tool="list_risk_types", retire_typed_tools=True,
    ),
}
