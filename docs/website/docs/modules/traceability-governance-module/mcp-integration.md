---
sidebar_position: 62
---

# AI assistant (MCP) integration

Traceability & Governance contributes 67 tools to ReqTrackManager's [MCP server](../../api-integrations/ai-assistants-mcp/overview.md), the same mechanism an AI assistant like Claude Code uses to read and update the other modules. They register automatically when the module is enabled for an organisation. Tool names start with `traceability_`. Tools for a [sub-component](./overview.md#parts-of-the-module) that is switched off answer *not found*.

Writes follow the usual MCP write mode: the server must have writes enabled, and the signed-in account's own permission decides what it may change. A governance tool needs **Manage project governance** or **Manage organisation governance**; creating a traceability rule or matrix needs **Manage project traceability** or **Manage organisation traceability**. Requesting an exception needs only the right to read the record.

Generating a matrix without saving it stores nothing, but it sends the definition, so it needs write mode too. So does **previewing a policy import** or **a setup import**, which sends the file; it writes nothing, and importing a file is not a tool.

The approval policy tools can name roles and groups, can set **Only these may approve** and, with `subtype`, can limit a policy to one requirement, decision or workflow type. Loosening that restriction is refused for a tool, as for every personal access token, so a person does it in the application.

**No tool approves a record or an exception, or finalises a baseline.** Deleting a profile, adding or removing an exemption, and changing or deleting a rule or matrix also have no tool, because each can lift a control and stays a person's act in the application.

## What's covered

| Category | Tools |
| --- | --- |
| Read a project | `export_project_governance_policy_file`, `preview_project_governance_policy_import`, `export_project_governance_setup_file`, `preview_project_governance_setup_import`, `get_governance_health`, `get_governance_health_settings`, `list_project_governance_profiles`, `list_project_owned_governance_profiles`, `get_project_approval_policies`, `get_project_review_policies`, `get_project_link_review_policy`, `get_project_configuration_requirements`, `get_project_baseline_policy`, `preview_baseline_checks` |
| Write a project | `set_governance_health_settings`, `refresh_governance_health`, `create_project_governance_profile`, `set_project_governance_profile_choice`, `set_project_approval_policy`, `set_project_review_policy`, `set_project_link_review_policy`, `set_project_configuration_requirements`, `apply_project_configuration_requirements`, `set_project_baseline_policy` |
| Read the organisation | `export_governance_policy_file`, `preview_governance_policy_import`, `export_governance_setup_file`, `preview_governance_setup_import`, `list_governance_profiles`, `get_governance_profile`, `get_governance_health_defaults`, `get_profile_lifecycle_policy`, `get_profile_stage_workflow_policy`, `get_profile_approval_policy`, `get_profile_review_policy`, `get_profile_link_review_policy`, `get_profile_configuration_requirements`, `get_profile_baseline_policy`, `list_profile_required_groups` |
| Write the organisation | `create_governance_profile`, `update_governance_profile`, `set_governance_profile_targets`, `set_governance_health_defaults`, `set_profile_lifecycle_required`, `set_profile_lifecycle_skip`, `set_profile_stage_workflow_policy`, `set_profile_approval_policy`, `set_profile_review_policy`, `set_profile_link_review_policy`, `set_profile_configuration_requirements`, `apply_profile_configuration_requirements`, `set_profile_baseline_policy` |
| Read traceability | `list_traceability_rules`, `get_traceability_rule_options`, `get_traceability_status`, `list_traceability_matrices`, `get_traceability_matrix_options`, `get_traceability_matrix`, `generate_traceability_matrix`, `get_traceability_coverage`, `list_traceability_exceptions`, `list_profile_traceability_rules`, `list_profile_traceability_matrices` |
| Write traceability | `create_traceability_rule`, `create_traceability_matrix`, `request_traceability_exception`, `create_profile_traceability_rule`, `create_profile_traceability_matrix` |

## What you can ask for

| You ask | Tool it maps to |
| --- | --- |
| "How healthy is this project?" | `get_governance_health` |
| "Show every traceability matrix, or how far each is reached." | `get_traceability_matrices_report`, `get_traceability_coverage_report` |
| "List the traceability exceptions and whether each is in force." | `get_traceability_exceptions_report` |
| "Which profiles apply to this project, and why?" | `list_project_governance_profiles` |
| "Who may approve a Decision here, and from which profile?" | `get_project_approval_policies` |
| "Would a stage baseline pass right now?" | `preview_baseline_checks` |
| "Require a description on every Requirement before a stage baseline." | `set_project_baseline_policy` |
| "Create an Opt-in profile for safety-critical projects." | `create_governance_profile` |
| "Export our governance profiles to a file." | `export_governance_policy_file` |
| "What would importing this policy file change?" | `preview_governance_policy_import` |
| "Export our whole governance setup." | `export_governance_setup_file` |
| "What would importing this setup file change, and what would it remove?" | `preview_governance_setup_import` |
| "What does this project expect of a Requirement, or what does this one still lack?" | `get_record_expectations` (an MCP server tool, not one of the module's) |
| "Which requirements have no links, and which fail a rule?" | `get_traceability_coverage` |
| "Show business requirements against the project requirements derived from them." | `generate_traceability_matrix` |

## Cautions

- Creating an **Enforced** profile, changing its policy or targets, or setting a profile's mode to Enforced changes the rules for every project it reaches, and keeps the module switched on in them. An assistant should confirm with the person first.
- A snapshot's check results can be **carried forward** from an earlier run. The health read says which, and an assistant should not describe a carried-forward result as current.
- `set_governance_health_settings` replaces every field, so an assistant sends the values it wants to keep.

See the [Agent skill](../../api-integrations/ai-assistants-mcp/agent-skill.mdx) for the generated, always-current list of module tools.
