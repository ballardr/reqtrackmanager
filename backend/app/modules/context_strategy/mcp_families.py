"""
Module: modules.context_strategy.mcp_families

Declares which generic MCP tool families reach the context_strategy module's typed tools: the relationships and
supersessions of its records, its type vocabularies, and the tools that stay typed with their reasons.

The declarations name tools the module already declares, so every route's rights and approval gates apply unchanged
(`registry.McpPart`, `McpVocabulary`, `ModuleDefinition.mcp_kept_typed`).
"""

from __future__ import annotations

from collections.abc import Mapping

from app.modules.registry import McpPart, McpVocabulary

MCP_PARTS: Mapping[str, Mapping[str, McpPart]] = {
    "strategy": {
        "relationship": McpPart(
            label="Relationship", summary="A relationship from the strategy to another strategy-layer record.",
            list_tool="list_strategy_relationships", create_tool="create_strategy_relationship",
            retire_typed_tools=True,
        ),
        "supersession": McpPart(
            label="Supersession", summary="A newer strategy that replaces this one.",
            create_tool="create_strategy_supersession",
            retire_typed_tools=True,
        ),
    },
    "pain_point": {
        "relationship": McpPart(
            label="Relationship", summary="A relationship from the pain point to another record.",
            list_tool="list_pain_point_relationships", create_tool="create_pain_point_relationship",
            retire_typed_tools=True,
        ),
    },
    "guiding_principle": {
        "relationship": McpPart(
            label="Relationship", summary="A relationship from the guiding principle to another record.",
            list_tool="list_guiding_principle_relationships", create_tool="create_guiding_principle_relationship",
            retire_typed_tools=True,
        ),
        "supersession": McpPart(
            label="Supersession", summary="A newer guiding principle that replaces this one.",
            create_tool="create_guiding_principle_supersession",
            retire_typed_tools=True,
        ),
    },
    "open_question": {
        "relationship": McpPart(
            label="Relationship", summary="A relationship from the open question to another record.",
            list_tool="list_open_question_relationships", create_tool="create_open_question_relationship",
            retire_typed_tools=True,
        ),
    },
}

MCP_VOCABULARIES: Mapping[str, McpVocabulary] = {
    "strategy_types": McpVocabulary(
        label="Strategy types", summary="The kinds of strategy a project offers, each with its code prefix.",
        list_tool="list_strategy_types",
        retire_typed_tools=True,
    ),
    "pain_point_types": McpVocabulary(
        label="Pain point types", summary="The kinds of pain point a project offers.", list_tool="list_pain_point_types",
        retire_typed_tools=True,
    ),
}

MCP_KEPT_TYPED: Mapping[str, tuple[str, ...]] = {
    "Scores of a pain point against the project's scoring criteria, with a ranking and a set operation of its own.": (
        "list_pain_point_scores", "get_pain_point_scores", "set_pain_point_scores",
    ),
}
