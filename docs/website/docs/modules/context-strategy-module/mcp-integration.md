---
sidebar_position: 21
---

# AI assistant (MCP) integration

An AI assistant reads and changes Strategies, Pain Points, Guiding Principles and Open Questions through ReqTrackManager's [MCP server](../../api-integrations/ai-assistants-mcp/overview.md). They are the [generic record tools](../../api-integrations/ai-assistants-mcp/overview.md#generic-record-tools) and [parts, settings, vocabularies and reports tools](../../api-integrations/ai-assistants-mcp/overview.md#parts-settings-vocabularies-and-reports) that every module shares, called with the names below; three further tools cover Pain Point scoring. They work while the module, and the part that holds the record type, is on for the project.

## What is available

| Record type | Moves | Parts |
| --- | --- | --- |
| `strategy` | `propose`, `submit_for_review`, `send_back`, `approve`, `supersede`, `retire` | `relationship`, `supersession` |
| `pain_point` | `accept`, `close`, `reject`, `mark_duplicate` | `relationship` |
| `guiding_principle` | `propose`, `send_back`, `approve`, `retire` | `relationship`, `supersession` |
| `open_question` | `investigate`, `resolve` | `relationship` |

Each can be listed, read, created, edited and commented on. A Future state is a `strategy` of that type.

| Kind | Name |
| --- | --- |
| Vocabularies | `context_strategy.strategy_types`, `context_strategy.pain_point_types` |
| Scoring tools | `context_strategy_list_pain_point_scores`, `context_strategy_get_pain_point_scores`, `context_strategy_set_pain_point_scores` |
| Reports | The nine [reports](./reports.md), run with `run_report` (for example `context_strategy.pain-point-prioritisation`) |

## What you can ask for

| You ask | What the assistant calls |
| --- | --- |
| "What Strategies does this project have?" | `list_records` for `strategy` |
| "What Open Questions are still unresolved?" | `list_records` for `open_question` |
| "Which Pain Points should we fix first?" | `run_report` for `context_strategy.pain-point-prioritisation` |
| "How is this Pain Point scored?" | `context_strategy_get_pain_point_scores` |
| "Score this Pain Point for the BVLOS pilot persona." | `context_strategy_set_pain_point_scores` |
| "Link this Pain Point to the Strategy it drives." | `create_artefact_link` |
| "Accept this Pain Point." | `transition_record` with `accept` |
| "Record that this Strategy supersedes the old one." | `create_record_part` for `supersession` |

## Rules

- **Four moves are approvals:** `approve` of a Strategy or a Guiding Principle, `retire` of a Guiding Principle and `resolve` of an Open Question. Each needs the caller's own permission and [AI approval](../../api-integrations/ai-assistants-mcp/overview.md#write-mode) enabled on both the organisation and the project.
- **Setting scores replaces all of a Pain Point's scores,** so an assistant reads them first.
- **Everything is project-scoped.** A Strategy or Guiding Principle that belongs to the organisation is not changed through these tools.
- A project may restrict who submits Pain Points. An assistant is then refused, as the person would be.
- An `owner` is `{"type": "user" | "org_group" | "project_group", "id": …}` (see [Groups as owners](./overview.md#groups-as-owners)).
- No tool attaches a file.

## Where this fits

See [Relationships and types](./relationships-and-types.md) for what each relationship means. [AI assistants (MCP) → Overview](../../api-integrations/ai-assistants-mcp/overview.md) describes connecting a client, write mode and default scope, and the [Agent skill](../../api-integrations/ai-assistants-mcp/agent-skill.mdx) carries the guidance an assistant follows.
