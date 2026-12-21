"""
Module: modules.decisions.mcp_families

Declares which generic MCP tool families reach the decisions module's typed tools: the parts of a decision and its type
and template vocabularies.

The declarations name tools the module already declares, so every route's rights apply unchanged
(`registry.McpPart`, `McpVocabulary`).
"""

from __future__ import annotations

from collections.abc import Mapping

from app.modules.registry import McpPart, McpVocabulary

MCP_PARTS: Mapping[str, Mapping[str, McpPart]] = {
    "decision": {
        "relationship": McpPart(
            label="Relationship", summary="A record this decision is related to.", list_tool="list_decision_relationships",
            retire_typed_tools=True,
        ),
        "file": McpPart(label="File", summary="A file attached to the decision.", list_tool="list_decision_files", retire_typed_tools=True),
    },
}

MCP_VOCABULARIES: Mapping[str, McpVocabulary] = {
    "decision_types": McpVocabulary(
        label="Decision types", summary="The kinds of decision a project offers.", list_tool="list_decision_types",
        retire_typed_tools=True,
    ),
    "decision_templates": McpVocabulary(
        label="Decision templates", summary="The templates an organisation offers for writing a decision.",
        list_tool="list_decision_templates",
        retire_typed_tools=True,
    ),
}
