"""
Module: modules.compliance.mcp_families

Declares which generic MCP tool families reach the compliance module's typed tools: the links of an evidence record, its
organisation vocabularies and settings, and the tools that stay typed with their reasons.

The declarations name tools the module already declares, so every route's rights and approval gates apply unchanged
(`registry.McpPart`, `McpSetting`, `McpVocabulary`, `ModuleDefinition.mcp_kept_typed`).
"""

from __future__ import annotations

from collections.abc import Mapping

from app.modules.registry import McpPart, McpSetting, McpVocabulary

MCP_PARTS: Mapping[str, Mapping[str, McpPart]] = {
    "compliance_evidence": {
        "requirement_link": McpPart(
            label="Requirement link", summary="A link from the evidence to a project requirement it supports.",
            create_tool="link_evidence_to_requirement", delete_tool="unlink_evidence_from_requirement",
            retire_typed_tools=True,
        ),
        "action_link": McpPart(
            label="Action link", summary="A link from the evidence to a required action assessment it supports.",
            create_tool="link_evidence_to_action_assessment", delete_tool="unlink_evidence_from_action_assessment",
            retire_typed_tools=True,
        ),
        "file": McpPart(
            label="File", summary="A file linked to the evidence.",
            list_tool="list_evidence_files", create_tool="link_evidence_file", delete_tool="unlink_evidence_file",
            retire_typed_tools=True,
        ),
    },
}

MCP_SETTINGS: Mapping[str, McpSetting] = {
    "org_settings": McpSetting(
        label="Compliance settings", summary="An organisation's compliance settings.", update_tool="update_org_settings",
        retire_typed_tools=True,
    ),
}

MCP_VOCABULARIES: Mapping[str, McpVocabulary] = {
    "action_types": McpVocabulary(
        label="Required action types", summary="The kinds of required action a standard's requirement can ask for.",
        list_tool="list_action_types", create_tool="create_action_type",
        changes={"rename": "rename_action_type", "move": "move_action_type"}, delete_tool="delete_action_type",
        retire_typed_tools=True,
    ),
    "mapping_relationship_types": McpVocabulary(
        label="Mapping relationship types", summary="The kinds of relationship between requirements of two standards.",
        list_tool="list_mapping_relationship_types", create_tool="create_mapping_relationship_type",
        changes={"update": "update_mapping_relationship_type", "move": "move_mapping_relationship_type"},
        delete_tool="delete_mapping_relationship_type",
        retire_typed_tools=True,
    ),
}

_MULTI_ID = (
    "Addressed through two or three identifiers (the standard, its version, the requirement or the project's assignment) "
    "that the generic tools' single record identifier cannot carry."
)

MCP_KEPT_TYPED: Mapping[str, tuple[str, ...]] = {
    _MULTI_ID: (
        "list_standards", "get_standard_version", "list_standard_versions", "list_requirements", "create_standard",
        "update_standard", "archive_standard", "unarchive_standard", "update_standard_applicability_default",
        "create_standard_exclusion", "remove_standard_exclusion", "create_standard_version", "update_standard_version",
        "publish_standard_version", "retire_standard_version", "create_requirement", "update_requirement",
        "clarify_requirement", "delete_requirement", "move_requirement", "create_required_action",
        "update_required_action", "delete_required_action", "move_required_action", "list_required_actions",
        "list_requirement_mappings", "get_standard_version_diff", "create_requirement_mapping",
        "archive_requirement_mapping", "unarchive_requirement_mapping", "create_standard_review",
        "update_standard_review", "delete_standard_review", "list_standard_reviews", "assign_standard_to_project",
        "admin_assign_standard_to_project", "archive_project_compliance", "unarchive_project_compliance",
        "migrate_project_compliance_version", "list_project_compliance", "list_project_compliance_requirements",
        "list_project_compliance_reviews", "update_requirement_applicability", "update_requirement_assessment",
        "update_required_action_assessment", "list_required_action_assessments", "create_project_review",
        "update_project_review", "delete_project_review", "link_review_evidence", "unlink_review_evidence",
    ),
    "An approval step of a project's requirement assessment, with its own gate, separation of duties and AI-approval "
    "opt-in.": (
        "submit_requirement_for_approval", "approve_requirement", "reject_requirement",
        "complete_required_action_assessment", "uncomplete_required_action_assessment",
    ),
    "A report of the project's compliance position or of what needs attention, with a result shape of its own.": (
        "get_project_status", "list_non_compliant_requirements", "list_expiring_evidence", "list_pending_approvals",
        "list_reviews_due",
    ),
}
