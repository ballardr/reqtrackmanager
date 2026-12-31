"""
Module: modules.stakeholders.mcp_families

Declares which generic MCP tool families reach the stakeholders module's typed tools: the relationships, memberships and
participants of its records, its relationship vocabulary, and the tools that stay typed with their reasons.

The declarations name tools the module already declares, so every route's rights and visibility rules apply unchanged
(`registry.McpPart`, `McpVocabulary`, `ModuleDefinition.mcp_kept_typed`).
"""

from __future__ import annotations

from collections.abc import Mapping

from app.modules.registry import McpPart, McpVocabulary

MCP_PARTS: Mapping[str, Mapping[str, McpPart]] = {
    "stakeholder": {
        "relationship": McpPart(
            label="Relationship", summary="A relationship from the stakeholder to another stakeholder or persona.",
            list_tool="list_stakeholder_relationships", create_tool="add_stakeholder_relationship",
            delete_tool="remove_stakeholder_relationship",
            retire_typed_tools=True,
        ),
        "persona": McpPart(
            label="Persona", summary="A persona the stakeholder is linked to.",
            list_tool="list_stakeholder_personas", create_tool="add_stakeholder_persona",
            delete_tool="remove_stakeholder_persona",
            retire_typed_tools=True,
        ),
        "engagement": McpPart(
            label="Engagement", summary="An engagement the stakeholder took part in.", list_tool="list_stakeholder_engagements",
            retire_typed_tools=True,
        ),
    },
    "persona": {
        "relationship": McpPart(
            label="Relationship", summary="A relationship from the persona to a stakeholder or another persona.",
            list_tool="list_persona_relationships", create_tool="add_persona_relationship",
            delete_tool="remove_persona_relationship",
            retire_typed_tools=True,
        ),
    },
    "stakeholder_need": {
        "holder": McpPart(
            label="Holder", summary="A stakeholder or group that holds the need.",
            list_tool="list_need_holders", create_tool="add_need_holder",
            retire_typed_tools=True,
        ),
        "requirement": McpPart(
            label="Requirement", summary="A requirement that answers the need.",
            list_tool="list_need_requirements", create_tool="add_need_requirement", delete_tool="remove_need_requirement",
            retire_typed_tools=True,
        ),
    },
    "stakeholder_group": {
        "member": McpPart(
            label="Member", summary="A stakeholder in the group.",
            create_tool="add_stakeholder_to_group", delete_tool="remove_stakeholder_from_group",
            retire_typed_tools=True,
        ),
    },
    "engagement": {
        "participant": McpPart(
            label="Participant", summary="A stakeholder who took part in the engagement.",
            list_tool="list_engagement_participants", create_tool="add_engagement_participant",
            delete_tool="remove_engagement_participant",
            retire_typed_tools=True,
        ),
        "anonymous_participant": McpPart(
            label="Anonymous participant", summary="A participant recorded without a stakeholder record.",
            list_tool="list_anonymous_participants", create_tool="add_anonymous_participant",
            retire_typed_tools=True,
        ),
        "persona": McpPart(
            label="Persona", summary="A persona the engagement was held for.",
            list_tool="list_engagement_personas", create_tool="add_engagement_persona", delete_tool="remove_engagement_persona",
            retire_typed_tools=True,
        ),
        "audience": McpPart(
            label="Audience", summary="A stakeholder group the engagement was held for.",
            list_tool="list_engagement_audiences", create_tool="add_engagement_audience",
            delete_tool="remove_engagement_audience",
            retire_typed_tools=True,
        ),
        "outcome": McpPart(
            label="Outcome", summary="A record the engagement produced.",
            list_tool="list_engagement_outcomes", create_tool="add_engagement_outcome", delete_tool="remove_engagement_outcome",
            retire_typed_tools=True,
        ),
        "prompt": McpPart(
            label="Prompt", summary="A question or topic prepared for the engagement.",
            list_tool="list_engagement_prompts", create_tool="add_engagement_prompt", update_tool="update_engagement_prompt",
            retire_typed_tools=True,
        ),
        "finding": McpPart(
            label="Finding", summary="A research finding recorded from the engagement.",
            list_tool="list_engagement_findings", create_tool="create_research_finding",
            retire_typed_tools=True,
        ),
    },
    "research_finding": {
        "outcome": McpPart(
            label="Outcome", summary="A record the finding led to.",
            list_tool="list_finding_outcomes", create_tool="add_finding_outcome", delete_tool="remove_finding_outcome",
            retire_typed_tools=True,
        ),
    },
}

MCP_VOCABULARIES: Mapping[str, McpVocabulary] = {
    "relationship_kinds": McpVocabulary(
        label="Relationship kinds", summary="The kinds of relationship between stakeholders and personas.",
        list_tool="list_relationship_kinds",
        retire_typed_tools=True,
    ),
}

MCP_KEPT_TYPED: Mapping[str, tuple[str, ...]] = {
    "Permanent removal of a whole record; it stays a named tool so a client's approval prompt names the action.": (
        "delete_stakeholder_group",
    ),
    "Who may see one record: a set and a reset of its visibility, with an access meaning of their own.": (
        "set_persona_visibility", "reset_persona_visibility", "set_stakeholder_visibility", "reset_stakeholder_visibility",
    ),
    "A holder removed through two identifiers (its kind and the holder) that one part identifier cannot carry.": (
        "remove_need_holder",
    ),
    "A query across the project's relationships (the targets a relationship may name, the incoming ones).": (
        "list_relationship_targets", "list_incoming_relationships",
    ),
}
