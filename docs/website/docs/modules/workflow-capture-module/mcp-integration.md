---
sidebar_position: 11
---

# AI assistant (MCP) integration

The module contributes 48 tools, named `workflow_capture_*`, to the [MCP server](../../api-integrations/ai-assistants-mcp/overview.md). They register when the module is enabled for an organisation.

| Group | Tools |
| --- | --- |
| **Read** (12) | `list_workflows`, `list_workflow_types`, `get_workflow`, `list_steps`, `get_step`, `check_workflow`, `list_versions`, `get_linked_records`, `get_related_records`, `get_actor_options`, `list_call_targets`, `preview_publish` |
| **Build an outline** (24) | `create_workflow`, `update_workflow`, `delete_workflow`, `add_lane`, `update_lane`, `set_lane_actor`, `delete_lane`, `add_area`, `add_standard_areas`, `update_area`, `delete_area`, `add_stage`, `update_stage`, `delete_stage`, `add_step`, `update_step`, `move_step`, `delete_step`, `add_flow`, `update_flow`, `delete_flow`, `set_views`, `preview_bpmn_import`, `import_bpmn` |
| **Move and revise** (3) | `transition_workflow`, `start_revision`, `save_version` |
| **Copy, replace and publish** (4) | `copy_workflow`, `supersede_workflow`, `link_addresses`, `publish_workflow` |
| **Reports** (5, read) | One tool per [report](./reports-and-export.md#reports) |

## Rules

- **Writes** need the server's writes switch and the **Workflow Author** role; the server refuses what the person could not do on screen. Links to Pain Points and Requirements use the core link tools.
- **Approved workflows are read-only.** Every writing tool is refused, naming `start_revision`, until a draft revision exists. See [Approval, revisions and versions](./approval-and-versions.md).
- **Approving through MCP** needs the project's and the organisation's AI approval settings both on, and an approver right. A draft is checked by `check_workflow` first; errors block submission and approval.
- **Concurrent edits.** Each update quotes the `row_version` last read; a conflict means the record changed and must be read again.
- **Import of BPMN** is previewed first (`preview_bpmn_import` lists what is dropped or implied) and creates a new draft; drawing positions are not kept. An assistant does not write BPMN XML to build a workflow.
- **Deletion is permanent.** Prefer `transition_workflow` to Withdrawn, which is reversible; a record with links or comments is refused unless links are deleted explicitly.
- A person's name reaches a report or drawing only where the organisation's personal-data policy allows it.

See [AI assistants (MCP)](../../api-integrations/ai-assistants-mcp/overview.md) for connecting a client.
