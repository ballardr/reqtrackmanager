---
sidebar_position: 7
---

# AI assistant (MCP) integration

An AI assistant reads and changes compliance data through ReqTrackManager's [MCP server](../../api-integrations/ai-assistants-mcp/overview.md). The module contributes 61 tools, 17 that read and 44 that write, because a requirement of a standard and a project's assessment of it are addressed through their standard and cannot be reached as plain records. They work while the module is on.

| Area | How it is reached |
| --- | --- |
| Standards, versions, requirements and required actions; assignment to projects; applicability and assessment; reviews; mappings | The module's own tools, named `compliance_…` |
| Evidence | The [generic record tools](../../api-integrations/ai-assistants-mcp/overview.md#generic-record-tools), record type `compliance_evidence`, with the parts `requirement_link`, `action_link` and `file` and the move `revalidate` |
| Required action types and mapping relationship types | The [vocabulary tools](../../api-integrations/ai-assistants-mcp/overview.md#parts-settings-vocabularies-and-reports): `compliance.action_types`, `compliance.mapping_relationship_types` |
| Compliance settings | `get_setting` and `update_setting` for `compliance.org_settings` |
| Reports | `run_report` for `compliance.compliance-assessment` and `compliance.compliance-roll-up` |
| Links from a project's Requirement to a clause | The core link tools; a clause is the record type `compliance_requirement` |

A write tool needs write mode and the caller's own role. See [Write mode](../../api-integrations/ai-assistants-mcp/overview.md#write-mode).

## Rules

- **Approving or rejecting a requirement's assessment is an approval.** `compliance_approve_requirement` and `compliance_reject_requirement` need [AI approval](../../api-integrations/ai-assistants-mcp/overview.md#write-mode) enabled on both the organisation and the project. `compliance_submit_requirement_for_approval` decides nothing and needs no opt-in.
- An owner or assignee is `{"type": "user" | "org_group" | "project_group", "id": …}` (see [Groups as owners and assignees](./overview.md#groups-as-owners-and-assignees)). A standard, and a review of a standard, take users and organisation groups only.
- No tool grants a role on a standard, imports a standard from a file or uploads an evidence file.

## What you can ask for

| You ask | What the assistant calls |
| --- | --- |
| "What compliance standards does this organisation have?" | `compliance_list_standards` |
| "What requirements are in v1.1 of the Customer Security Addendum?" | `compliance_list_requirements` |
| "How compliant is this project against its assigned standards?" | `compliance_get_project_status` |
| "Which requirements on this project are Non-Compliant right now?" | `compliance_list_non_compliant_requirements` |
| "Is any of this project's evidence about to expire?" | `compliance_list_expiring_evidence` |
| "What's waiting on approval for this project?" | `compliance_list_pending_approvals` |
| "Are there any compliance reviews overdue on this project?" | `compliance_list_reviews_due` |
| "What does this requirement map to in our other standards?" | `compliance_list_requirement_mappings` |
| "Give me this project's compliance assessment with its evidence." | `run_report` for `compliance.compliance-assessment` |
| "What is outstanding across every project?" | `run_report` for `compliance.compliance-roll-up` |
| "What changes between v1.0 and v1.1 of this standard?" | `compliance_get_standard_version_diff` |

## What you can ask it to do (write mode)

| You ask | What the assistant calls |
| --- | --- |
| "Mark this requirement Compliant, with this justification." | `compliance_update_requirement_assessment` |
| "Assign the ISO 27001 v2 standard to this project." | `compliance_assign_standard_to_project` |
| "Log this piece of evidence and link it to that requirement." | `create_record` for `compliance_evidence` |
| "Submit this requirement's assessment for approval." | `compliance_submit_requirement_for_approval` |
| "Approve/reject this requirement's assessment." (needs AI approval, above) | `compliance_approve_requirement` / `compliance_reject_requirement` |
| "Schedule a review of this standard for next quarter." | `compliance_create_standard_review` |
| "Migrate this assignment to the new published version." | `compliance_migrate_project_compliance_version` |

## Where this fits

See [Reporting and export](./reporting-and-export.md) for the same data as a PDF or CSV report. [AI assistants (MCP) → Overview](../../api-integrations/ai-assistants-mcp/overview.md) describes connecting a client, write mode and default scope, and the [Agent skill](../../api-integrations/ai-assistants-mcp/agent-skill.mdx) carries the guidance an assistant follows.
