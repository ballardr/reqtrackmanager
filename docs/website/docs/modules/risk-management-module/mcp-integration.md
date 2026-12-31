---
sidebar_position: 37
---

# AI assistant (MCP) integration

An AI assistant reads and changes Risks through ReqTrackManager's [MCP server](../../api-integrations/ai-assistants-mcp/overview.md). The module has no tools of its own. They are the [generic record tools](../../api-integrations/ai-assistants-mcp/overview.md#generic-record-tools) and [parts, settings, vocabularies and reports tools](../../api-integrations/ai-assistants-mcp/overview.md#parts-settings-vocabularies-and-reports) that every module shares, called with the names below. They work while the module is on for the project.

```mermaid
flowchart LR
    A["AI assistant"] --> G["Generic tools<br/>list_records, transition_record,<br/>run_report and others"]
    G -->|"record type risk"| R["Risk Management's own operations"]
    R --> C["The person's role, checks,<br/>approval gate and audit"]
```

## What is available

| Kind | Name | Notes |
| --- | --- | --- |
| Record type | `risk` | List, read, create and edit; comments. The move `transition` takes the target status |
| Parts of a Risk | `treatment`, `review`, `version` | Treatments are judged, and reviews recorded, through the part tools. Versions are read only |
| Setting | `risk_management.scoring_scheme` | Read it for the level ids before setting ratings |
| Vocabulary | `risk_management.risk_types` | The Risk types the project offers |
| Reports | `risk_management.risk-register`, `risk_management.risk-exposure`, `risk_management.treatment-coverage`, `risk_management.review-schedule` | Read only; see [Reports](./reports.md) |

A connection with the preset `risk` lists these tools and those for Decisions.

## What you can ask for

| You ask | What the assistant calls |
| --- | --- |
| "Which Risks have no effective treatment?" | `list_records` for `risk`, filtered by `effectively_treated`; or the treatment coverage report |
| "Which Risk reviews are overdue?" | `run_report` for `risk_management.review-schedule` |
| "Show the risk exposure before and after treatment." | `run_report` for `risk_management.risk-exposure` |
| "Why does RSK-004's treatment need reassessment?" | `list_record_parts` for `treatment` |
| "Add a supply-chain Risk about the modem." | `create_record` for `risk` |
| "Mark the diagnostics treatment on RSK-001 as effective." | `update_record_part` for `treatment` |
| "Record a confirmed review of RSK-001, next one in a month." | `create_record_part` for `review` |

## Rules

- **Accepting a Risk is an approval.** It needs the Risk Acceptor role and [AI approval](../../api-integrations/ai-assistants-mcp/overview.md#write-mode) enabled on both the organisation and the project. Other moves need no opt-in.
- **Ratings are never set directly.** An assistant sets levels, and the ratings are derived from them.
- **Treatments are links.** They are made with the core link tools (a Requirement *Mitigates* the Risk; the Risk is *Treated by* an Action) and then judged.
- A Risk is withdrawn or abandoned with `withdraw_record` or `abandon_record`. No tool deletes a Risk or attaches a file.
- A Risk's `owner` is `{"type": "user" | "org_group" | "project_group", "id": …}`, so a group can own it.

## Where this fits

See [Treatment and relationships](./treatment-and-relationships.md) for what a verdict means. [AI assistants (MCP) → Overview](../../api-integrations/ai-assistants-mcp/overview.md) describes connecting a client, write mode and default scope, and the [Agent skill](../../api-integrations/ai-assistants-mcp/agent-skill.mdx) carries the guidance an assistant follows.
