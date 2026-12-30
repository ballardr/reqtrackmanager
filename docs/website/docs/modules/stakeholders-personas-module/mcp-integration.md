---
sidebar_position: 28
---

# AI assistant (MCP) integration

An AI assistant reads and changes Stakeholders, Personas, their needs and the engagement log through ReqTrackManager's [MCP server](../../api-integrations/ai-assistants-mcp/overview.md). They are the [generic record tools](../../api-integrations/ai-assistants-mcp/overview.md#generic-record-tools) and [parts, settings, vocabularies and reports tools](../../api-integrations/ai-assistants-mcp/overview.md#parts-settings-vocabularies-and-reports) that every module shares, called with the names below; eight further tools cover what a plain read or edit does not. They work while the module is on for the project.

## What is available

| Record type | Operations and moves | Parts |
| --- | --- | --- |
| `stakeholder` | List, read, create, edit; `activate`, `retire` | `relationship`, `persona`, `engagement` |
| `persona` | List, read, create, edit; `activate`, `retire` | `relationship` |
| `stakeholder_need` | List, read, create, edit; `activate`, `retire` | `holder`, `requirement` |
| `engagement` | List, read, create, edit | `participant`, `anonymous_participant`, `persona`, `audience`, `outcome`, `prompt`, `finding` |
| `stakeholder_group` | List, create, edit | `member` |
| `research_finding` | List, edit | `outcome` |

| Kind | Name |
| --- | --- |
| Vocabulary | `stakeholders.relationship_kinds`: the relationships a record can have and what each can point at |
| Relationship lookups | `stakeholders_list_relationship_targets`, `stakeholders_list_incoming_relationships` |
| Visibility in a project | `stakeholders_set_stakeholder_visibility`, `stakeholders_reset_stakeholder_visibility`, and the same two for a Persona |
| Removal | `stakeholders_remove_need_holder`, `stakeholders_delete_stakeholder_group` |
| Reports | The five [reports](./reports.md), run with `run_report` (for example `stakeholders.engagement-staleness`) |

## What you can ask for

| You ask | What the assistant calls |
| --- | --- |
| "Which Personas do we have?" | `list_records` for `persona` |
| "Create a Persona for the remote pilot." | `create_record` for `persona` |
| "Which Stakeholders are in the Acme group?" | `list_records` for `stakeholder`, filtered by `group_id` |
| "Put Dana in the launch-site customers group." | `create_record_part` for `member` |
| "Who experiences this Pain Point?" | `stakeholders_list_incoming_relationships` |
| "Log today's call with Dana." | `create_record` for `engagement` |
| "Hide the supplier contact from this project." | `stakeholders_set_stakeholder_visibility` |
| "Who are we overdue to speak to?" | `run_report` for `stakeholders.engagement-staleness` |

## Rules

- **No move in this module is an approval,** so none needs the AI approval opt-in. Withdrawing a record that is in force does.
- **Permanent deletion of personal data is left to a person.** No tool deletes a Stakeholder, an Engagement, a prompt, an anonymous participant or a finding.
- Group tools edit the project's own groups. The organisation's are read only here.
- `prompt`, `anonymous_participant` and `finding` answer *not found* unless the project has **Research extras** on.
- An anonymous participant is a label, never a real name.

## Where this fits

See [Relationships](./relationships.md) for what each relationship means. [AI assistants (MCP) → Overview](../../api-integrations/ai-assistants-mcp/overview.md) describes connecting a client, write mode and default scope, and the [Agent skill](../../api-integrations/ai-assistants-mcp/agent-skill.mdx) carries the guidance an assistant follows.
