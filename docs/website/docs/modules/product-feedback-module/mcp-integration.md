---
sidebar_position: 47
---

# AI assistant (MCP) integration

An AI assistant reads, triages and updates Enhancement requests through ReqTrackManager's [MCP server](../../api-integrations/ai-assistants-mcp/overview.md). They are the [generic record tools](../../api-integrations/ai-assistants-mcp/overview.md#generic-record-tools) and [parts, settings, vocabularies and reports tools](../../api-integrations/ai-assistants-mcp/overview.md#parts-settings-vocabularies-and-reports) that every module shares, called with the names below; eight further tools cover demand, closing the loop and the inbox. They work while the module is on.

## What is available

| Kind | Name | Notes |
| --- | --- | --- |
| Record type | `enhancement_request` | List, read, create and edit; comments. Moves: `transition` (to a status), `merge`, `unmerge` |
| Parts of a request | `reference`, `version`, `merge` | External references, history and the requests merged into it |
| Settings | `product_feedback.feedback_settings`, `product_feedback.request_scoring_scheme`, `product_feedback.inbox_scoring_scheme` | Who may submit, and the criteria and models to score with |
| Vocabulary | `product_feedback.request_channels` | How a requester asked |
| Demand | `product_feedback_get_request_demand`, `product_feedback_set_requester_channel` | The requesters, the count and the weighted demand |
| Closing the loop | `product_feedback_list_open_loops`, `product_feedback_get_request_close_the_loop`, `product_feedback_mark_requesters_informed` | Which requesters are still to be told |
| Organisation inbox | `product_feedback_list_inbox_requests`, `product_feedback_create_inbox_request`, `product_feedback_move_inbox_request_to_project` | *Not found* while the inbox is switched off |
| Reports | The five [reports](./reports.md) | Run with `run_report`, for example `product_feedback.demand-ranking` |

## What you can ask for

| You ask | What the assistant calls |
| --- | --- |
| "What are our most-requested enhancements?" | `run_report` for `product_feedback.demand-ranking` |
| "Which requests have no Pain Point?" | `run_report` for `product_feedback.unlinked-requests` |
| "Which requests are still unscored on Ease?" | `list_records` for `enhancement_request`, filtered by `missing_axis` |
| "Who are the requesters of ENH-001, and how did each ask?" | `product_feedback_get_request_demand` |
| "Merge ENH-004 into ENH-001." | `transition_record` with `merge` |
| "Add the Jira epic FAL-214 as the delivery reference." | `create_record_part` for `reference` |
| "Who still needs to hear about the completed requests?" | `product_feedback_list_open_loops` |
| "What has been waiting more than 30 days?" | `run_report` for `product_feedback.triage-ageing` |

## Rules

- Requesters, Pain Points and Requirements are linked with the core link tools (**Requested by**, **Addresses** and **Realised by**).
- Rejecting a request needs a reason. Moving one to **Completed** is a person's judgement, so an assistant does it only when asked.
- Marking a requester as told records it and sends nothing.
- No tool deletes a request, or defines or hides scoring criteria.

## Where this fits

[AI assistants (MCP) → Overview](../../api-integrations/ai-assistants-mcp/overview.md) describes connecting a client, write mode and default scope, and the [Agent skill](../../api-integrations/ai-assistants-mcp/agent-skill.mdx) carries the guidance an assistant follows.
