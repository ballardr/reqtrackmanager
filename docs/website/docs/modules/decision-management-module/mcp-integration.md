---
sidebar_position: 12
---

# AI assistant (MCP) integration

An AI assistant reads, writes and, where allowed, decides Decisions through ReqTrackManager's [MCP server](../../api-integrations/ai-assistants-mcp/overview.md). The module has no tools of its own. They are the [generic record tools](../../api-integrations/ai-assistants-mcp/overview.md#generic-record-tools) and [parts, settings, vocabularies and reports tools](../../api-integrations/ai-assistants-mcp/overview.md#parts-settings-vocabularies-and-reports) that every module shares, called with the names below. They work while the module is on for the project.

## What is available

| Kind | Name | Notes |
| --- | --- | --- |
| Record type | `decision` | List, read, create and edit; comments. Moves: `propose`, `submit_for_review`, `approve`, `reject` |
| Parts of a Decision | `relationship`, `file` | What the Decision supersedes or links to, and its attached files. Read only |
| Vocabularies | `decisions.decision_types`, `decisions.decision_templates` | The types a project offers and the organisation's templates |
| Reports | `decisions.decision-register`, `decisions.approval-ageing`, `decisions.decision-log`, `decisions.rationale-coverage` | Read only; see [Reports](./reports.md) |

```mermaid
flowchart LR
    C["create_record<br/>(a Draft)"] --> U["update_record<br/>and links"] --> S["transition_record:<br/>submit_for_review"]
    S --> G{"AI approval on for the<br/>organisation and the project?"}
    G -->|no| P["A person decides"]
    G -->|yes| D["transition_record:<br/>approve or reject"]
```

## What you can ask for

| You ask | What the assistant calls |
| --- | --- |
| "What Decisions are recorded on this project?" | `list_records` for `decision` |
| "What did we decide about the authentication approach?" | `search_records`, then `get_record` |
| "Record a Decision to use connector X, addressing PP-004." | `create_record` for `decision`, with `links` |
| "Submit it for review." | `transition_record` with `submit_for_review` |
| "What does this Decision link to?" | `get_artefact_link_graph` |
| "What approvals have been waiting longest?" | `run_report` for `decisions.approval-ageing` |
| "Which Decisions have no linked Requirement?" | `run_report` for `decisions.rationale-coverage` |

## Rules

- **Approving and rejecting are approvals.** Each needs the Decision approval permission and [AI approval](../../api-integrations/ai-assistants-mcp/overview.md#write-mode) enabled on both the organisation and the project. Submitting for review decides nothing and needs no opt-in.
- An approved or withdrawn Decision cannot be edited. A Decision is withdrawn with `withdraw_record`; naming its successor adds the Supersedes link.
- No tool attaches a file.

## Where this fits

See [Relationships and templates](./relationships-and-templates.md) for what a Decision's relationships mean. [AI assistants (MCP) → Overview](../../api-integrations/ai-assistants-mcp/overview.md) describes connecting a client, write mode and default scope, and the [Agent skill](../../api-integrations/ai-assistants-mcp/agent-skill.mdx) carries the guidance an assistant follows.
