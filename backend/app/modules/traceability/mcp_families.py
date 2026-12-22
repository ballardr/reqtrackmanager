"""
Module: modules.traceability.mcp_families

Declares which generic MCP tool families reach the traceability module's typed tools: the governance settings of a
project and of a profile, the lists of profiles, rules and matrices, and the tools that stay typed with their reasons.

The declarations name tools the module already declares, so every route's rights apply unchanged
(`registry.McpSetting`, `McpVocabulary`, `ModuleDefinition.mcp_kept_typed`).
"""

from __future__ import annotations

from collections.abc import Mapping

from app.modules.registry import McpSetting, McpVocabulary

MCP_SETTINGS: Mapping[str, McpSetting] = {
    "health_settings": McpSetting(
        label="Governance health settings", summary="How a project's governance health is measured.",
        get_tool="get_governance_health_settings", update_tool="set_governance_health_settings",
        retire_typed_tools=True,
    ),
    "health_defaults": McpSetting(
        label="Governance health defaults", summary="An organisation's default health settings for its projects.",
        get_tool="get_governance_health_defaults", update_tool="set_governance_health_defaults",
        retire_typed_tools=True,
    ),
    "project_baseline_policy": McpSetting(
        label="Project baseline policy", summary="The checks a project's baseline must pass.",
        get_tool="get_project_baseline_policy", update_tool="set_project_baseline_policy",
        retire_typed_tools=True,
    ),
    "project_link_review_policy": McpSetting(
        label="Project link review policy", summary="What happens to a link when the record at its other end ends.",
        get_tool="get_project_link_review_policy", update_tool="set_project_link_review_policy",
        retire_typed_tools=True,
    ),
    "project_configuration_requirements": McpSetting(
        label="Project configuration requirements", summary="The modules and settings a project must have.",
        get_tool="get_project_configuration_requirements", update_tool="set_project_configuration_requirements",
        retire_typed_tools=True,
    ),
    "project_approval_policies": McpSetting(
        label="Project approval policies", summary="Who approves each kind of record in a project (the update names the type).",
        get_tool="get_project_approval_policies", update_tool="set_project_approval_policy",
        retire_typed_tools=True,
    ),
    "project_review_policies": McpSetting(
        label="Project review policies", summary="How often each kind of record is reviewed (the update names the type).",
        get_tool="get_project_review_policies", update_tool="set_project_review_policy",
        retire_typed_tools=True,
    ),
    "project_definition_status": McpSetting(
        label="Project definition status", summary="Which governance definitions a project owns or takes from its organisation.",
        get_tool="get_project_definition_status",
        retire_typed_tools=True,
    ),
    "organisation_definition_control": McpSetting(
        label="Organisation definition control", summary="Whether projects may define their own governance policies.",
        get_tool="get_project_definition_control",
        retire_typed_tools=True,
    ),
    "profile_targets": McpSetting(
        label="Profile targets", summary="The projects a governance profile applies to.",
        update_tool="set_governance_profile_targets",
        retire_typed_tools=True,
    ),
    "project_profile_choice": McpSetting(
        label="Project profile choice", summary="Whether a project takes a governance profile that offers a choice.",
        update_tool="set_project_governance_profile_choice",
        retire_typed_tools=True,
    ),
    "profile_lifecycle": McpSetting(
        label="Profile lifecycle policy", summary="The states a profile requires for each kind of record.",
        get_tool="get_profile_lifecycle_policy", update_tool="set_profile_lifecycle_required",
        retire_typed_tools=True,
    ),
    "profile_lifecycle_skip": McpSetting(
        label="Profile lifecycle skipping", summary="Whether a profile lets a record skip steps of its path.",
        update_tool="set_profile_lifecycle_skip",
        retire_typed_tools=True,
    ),
    "profile_stage_workflow": McpSetting(
        label="Profile stage workflow policy", summary="The stage workflow a profile requires.",
        get_tool="get_profile_stage_workflow_policy", update_tool="set_profile_stage_workflow_policy",
        retire_typed_tools=True,
    ),
    "profile_approval": McpSetting(
        label="Profile approval policy", summary="Who approves each kind of record under a profile (the update names the type).",
        get_tool="get_profile_approval_policy", update_tool="set_profile_approval_policy",
        retire_typed_tools=True,
    ),
    "profile_review": McpSetting(
        label="Profile review policy", summary="How often each kind of record is reviewed under a profile (the update names the type).",
        get_tool="get_profile_review_policy", update_tool="set_profile_review_policy",
        retire_typed_tools=True,
    ),
    "profile_link_review": McpSetting(
        label="Profile link review policy", summary="What happens to a link to an ended record under a profile.",
        get_tool="get_profile_link_review_policy", update_tool="set_profile_link_review_policy",
        retire_typed_tools=True,
    ),
    "profile_configuration": McpSetting(
        label="Profile configuration requirements", summary="The modules and settings a profile requires.",
        get_tool="get_profile_configuration_requirements", update_tool="set_profile_configuration_requirements",
        retire_typed_tools=True,
    ),
    "profile_baseline": McpSetting(
        label="Profile baseline policy", summary="The baseline checks a profile requires.",
        get_tool="get_profile_baseline_policy", update_tool="set_profile_baseline_policy",
        retire_typed_tools=True,
    ),
}

MCP_VOCABULARIES: Mapping[str, McpVocabulary] = {
    "governance_profiles": McpVocabulary(
        label="Governance profiles", summary="An organisation's governance profiles.",
        list_tool="list_governance_profiles", get_tool="get_governance_profile", create_tool="create_governance_profile",
        changes={"update": "update_governance_profile"},
        retire_typed_tools=True,
    ),
    "available_profiles": McpVocabulary(
        label="Profiles available to a project", summary="The organisation's profiles a project may take.",
        list_tool="list_project_governance_profiles",
        retire_typed_tools=True,
    ),
    "project_profiles": McpVocabulary(
        label="Project governance profiles", summary="The profiles a project owns.",
        list_tool="list_project_owned_governance_profiles", create_tool="create_project_governance_profile",
        retire_typed_tools=True,
    ),
    "rules": McpVocabulary(
        label="Traceability rules", summary="A project's traceability rules.",
        list_tool="list_traceability_rules", create_tool="create_traceability_rule",
        retire_typed_tools=True,
    ),
    "matrices": McpVocabulary(
        label="Traceability matrices", summary="A project's saved traceability matrices.",
        list_tool="list_traceability_matrices", create_tool="create_traceability_matrix",
        retire_typed_tools=True,
    ),
    "profile_rules": McpVocabulary(
        label="Profile traceability rules", summary="The traceability rules of a governance profile.",
        list_tool="list_profile_traceability_rules", create_tool="create_profile_traceability_rule",
        retire_typed_tools=True,
    ),
    "profile_matrices": McpVocabulary(
        label="Profile traceability matrices", summary="The traceability matrices of a governance profile.",
        list_tool="list_profile_traceability_matrices", create_tool="create_profile_traceability_matrix",
        retire_typed_tools=True,
    ),
    "profile_stale_policy": McpVocabulary(
        label="Profile stale record policy",
        summary=(
            "The thresholds a governance profile sets for reminding about and abandoning idle records, per record type "
            "(read them with the setting `profile_lifecycle`)."
        ),
        create_tool="set_profile_stale_policy",
        retire_typed_tools=True,
    ),
    "profile_required_groups": McpVocabulary(
        label="Profile required groups", summary="The groups a governance profile requires.",
        list_tool="list_profile_required_groups",
        retire_typed_tools=True,
    ),
}

MCP_KEPT_TYPED: Mapping[str, tuple[str, ...]] = {
    "An evaluation or read model with its own parameters and result shape (health, status, coverage, a matrix view, the "
    "baseline checks, the options a rule or matrix offers).": (
        "get_governance_health", "preview_baseline_checks", "get_traceability_status", "get_traceability_coverage",
        "get_traceability_matrix", "get_traceability_rule_options", "get_traceability_matrix_options",
        "generate_traceability_matrix",
    ),
    "An action with effects of its own, run on request (a health refresh, applying configuration requirements).": (
        "refresh_governance_health", "apply_project_configuration_requirements", "apply_profile_configuration_requirements",
    ),
    "A policy or setup file exported or previewed as a structured document before it is imported.": (
        "export_governance_policy_file", "preview_governance_policy_import", "export_project_governance_policy_file",
        "preview_project_governance_policy_import", "export_governance_setup_file", "preview_governance_setup_import",
        "export_project_governance_setup_file", "preview_project_governance_setup_import",
    ),
}
