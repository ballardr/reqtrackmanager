---
sidebar_position: 62
---

# AI assistant (MCP) integration

An AI assistant reads a project's governance and traceability, and sets much of it, through ReqTrackManager's [MCP server](../../api-integrations/ai-assistants-mcp/overview.md). They are the [generic record tools](../../api-integrations/ai-assistants-mcp/overview.md#generic-record-tools) and [parts, settings, vocabularies and reports tools](../../api-integrations/ai-assistants-mcp/overview.md#parts-settings-vocabularies-and-reports) that every module shares, called with the names below; 19 further tools cover health, checks, files and matrices. A [part of the module](./overview.md#parts-of-the-module) that is switched off answers *not found*.

## What is available

| Settings (`get_setting`, `update_setting`), each starting with `traceability.` | Covers |
| --- | --- |
| `project_approval_policies`, `project_review_policies`, `project_link_review_policy`, `project_baseline_policy`, `project_configuration_requirements` | A project's own policy, with the policy in effect and its sources |
| `profile_lifecycle`, `profile_lifecycle_skip`, `profile_stage_workflow`, `profile_approval`, `profile_review`, `profile_link_review`, `profile_configuration`, `profile_baseline`, `profile_targets` | What a profile sets, and the projects it reaches |
| `project_profile_choice` | Whether a project follows a Default or Opt-in profile |
| `health_settings`, `health_defaults` | Governance health, for a project and for the organisation |
| `project_definition_status`, `organisation_definition_control` | Which policy projects may define. Read only |

| Vocabularies (`list_vocabulary_entries` and, where a tool may, create and update), each starting with `traceability.` | Covers |
| --- | --- |
| `governance_profiles`, `project_profiles`, `available_profiles` | The organisation's profiles, a project's own and those that reach it |
| `rules`, `profile_rules`, `matrices`, `profile_matrices` | Traceability rules and matrices |
| `profile_stale_policy`, `profile_required_groups` | Inactivity thresholds and required groups of a profile |

| Purpose | Tools (each starts with `traceability_`) |
| --- | --- |
| Health and checks | `get_governance_health`, `refresh_governance_health`, `preview_baseline_checks` |
| Status and coverage | `get_traceability_status`, `get_traceability_coverage` |
| Matrices | `get_traceability_matrix`, `generate_traceability_matrix` |
| Choices for a rule or matrix | `get_traceability_rule_options`, `get_traceability_matrix_options` |
| Apply configuration requirements | `apply_project_configuration_requirements`, `apply_profile_configuration_requirements` |
| [Policy files](./profiles.md#exporting-and-importing-policy) and [setup files](./setup-files.md) | An export and an import preview of each, for a project and for the organisation |

An exception is the record type `traceability_exception`: an assistant can list and request one. The four reports, `traceability.traceability-matrices`, `traceability.traceability-coverage`, `traceability.traceability-exceptions` and `traceability.governance-policy`, are run with `run_report`.

## What you can ask for

| You ask | What the assistant calls |
| --- | --- |
| "How healthy is this project?" | `traceability_get_governance_health` |
| "Would a stage baseline pass right now?" | `traceability_preview_baseline_checks` |
| "Which profiles apply to this project, and why?" | `list_vocabulary_entries` for `traceability.available_profiles` |
| "Who may approve a Decision here, and from which profile?" | `get_setting` for `traceability.project_approval_policies` |
| "Require a description on every Requirement before a stage baseline." | `update_setting` for `traceability.project_baseline_policy` |
| "An Open Question cannot be completed until a Decision resolves it." | `create_vocabulary_entry` for `traceability.rules` |
| "Which Requirements have no links, and which fail a rule?" | `traceability_get_traceability_coverage`, then `traceability_get_traceability_status` |
| "Show business requirements against the project requirements derived from them." | `traceability_generate_traceability_matrix` |
| "What does this project expect of a Requirement?" | `get_record_expectations`, a core tool |
| "What would importing this policy file change?" | `traceability_preview_governance_policy_import` |
| "List the exceptions and whether each is in force." | `run_report` for `traceability.traceability-exceptions` |

## What stays with a person

| Action | Reason |
| --- | --- |
| Approve a record or an exception, or finalise a baseline | No tool of this module approves anything |
| Delete a profile, add or remove an exemption, change or delete a rule or matrix | Each can lift a control |
| Loosen **Only these may approve** | It widens who may approve |
| Change [required groups](./required-groups.md), or make a profile change that would grant or withdraw access through them | It changes who has access |
| Import a policy file or a setup file | An assistant can preview the import only |

## Cautions

- Creating an **Enforced** profile, changing its policy or targets, or setting a profile's mode to Enforced changes the rules for every project it reaches and keeps the module on in them. The assistant is instructed to confirm first.
- A Blocking rule can refuse links, status changes, approvals and baselines, so the assistant confirms before it creates one.
- Generating a matrix and previewing an import store nothing, but they send data, so they need write mode.
- A health snapshot's check results can be carried forward from an earlier run. The read says which.

## Where this fits

[AI assistants (MCP) → Overview](../../api-integrations/ai-assistants-mcp/overview.md) describes connecting a client, write mode and default scope, and the [Agent skill](../../api-integrations/ai-assistants-mcp/agent-skill.mdx) carries the guidance an assistant follows.
