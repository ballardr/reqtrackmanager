---
sidebar_position: 11
---

# AI assistant (MCP) integration

An AI assistant reads workflows and, in write mode, builds and revises them through the [MCP server](../../api-integrations/ai-assistants-mcp/overview.md). They are the [generic record tools](../../api-integrations/ai-assistants-mcp/overview.md#generic-record-tools) and [parts, settings, vocabularies and reports tools](../../api-integrations/ai-assistants-mcp/overview.md#parts-settings-vocabularies-and-reports) that every module shares, called with the names below; 14 further tools cover checks, copying, publishing and BPMN files. They work while the module is on.

## What is available

| Kind | Name | Notes |
| --- | --- | --- |
| Record type | `workflow` | List, read, create and edit. Moves: `transition` (to a status), `start_revision`, `publish`, `supersede` |
| Record type | `workflow_step` | List, read and edit. The move `move` reorders or nests a step |
| Parts of a workflow | `step`, `lane`, `area`, `stage`, `flow`, `version` | Added, edited and removed with the part tools. A new `version` is a saved copy |
| Vocabulary | `workflow_capture.workflow_types` | The types a project offers |
| Reports | The five [reports](./reports-and-export.md#reports) | Run with `run_report`, for example `workflow_capture.workflow-comparison` |

| Purpose | Tools (each starts with `workflow_capture_`) |
| --- | --- |
| Check and look up | `check_workflow`, `get_linked_records`, `get_related_records`, `get_actor_options`, `list_call_targets` |
| Build | `set_lane_actor`, `add_standard_areas`, `set_views` |
| Copy, relate and publish | `copy_workflow`, `link_addresses`, `preview_publish` |
| BPMN files | `preview_bpmn_import`, `import_bpmn` |
| Delete | `delete_workflow` |

```mermaid
flowchart LR
    C["create_record<br/>workflow"] --> P["create_record_part<br/>lanes, steps, flows"] --> K["check_workflow"]
    K -->|"errors"| P
    K -->|"no errors"| T["transition_record<br/>submit for review"]
```

## Rules

- **Writes** need write mode and the **Workflow Author** role. Links to Pain Points and Requirements use the core link tools.
- **An approved workflow is read only.** Every change is refused, naming `start_revision`, until a draft revision exists. See [Approval, revisions and versions](./approval-and-versions.md).
- **Approving through MCP** needs an approver's right and [AI approval](../../api-integrations/ai-assistants-mcp/overview.md#write-mode) enabled on both the organisation and the project. Errors that `check_workflow` reports block submission and approval.
- **Concurrent edits.** Each edit quotes the `row_version` last read. A conflict means that the record changed and must be read again.
- **A BPMN import** is previewed first, which lists what is dropped or implied, and creates a new draft. Drawing positions are not kept. An assistant does not write BPMN XML to build a workflow.
- **Deletion is permanent.** An assistant prefers `withdraw_record` or `abandon_record`, which can be reversed.
- A person's name reaches a report or drawing only where the organisation's personal data policy allows it.

## Where this fits

[AI assistants (MCP) → Overview](../../api-integrations/ai-assistants-mcp/overview.md) describes connecting a client, write mode and default scope, and the [Agent skill](../../api-integrations/ai-assistants-mcp/agent-skill.mdx) carries the guidance an assistant follows.
