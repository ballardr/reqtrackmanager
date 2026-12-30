---
sidebar_position: 10
---

# AI assistants

An AI assistant connected through the [MCP server](../../api-integrations/ai-assistants-mcp/overview.md) can read a project's architecture and, when writes are enabled, change it. Every tool calls the same endpoint as the screen, so the assistant sees and changes only what the person who connected it could.

```mermaid
flowchart LR
    A["AI assistant"] --> M["MCP server"]
    M -- "the person's own token" --> B["System Architecture endpoints"]
    B --> R["Architect role, module settings,<br/>shared-element visibility, audit"]
```

## What an assistant can do

Records are reached through the [generic record tools](../../api-integrations/ai-assistants-mcp/overview.md#generic-record-tools) with the record types `architecture_element`, `architecture_connection`, `architecture_diagram`, `architecture_state_machine_diagram` and `architecture_state`. Ports, states and transitions are parts of their element or diagram. Fourteen tools named `architecture_…` cover the rest: diagram text, the state machine model, shared elements, realised connections and deletion.

| Area | Read | Change (needs write mode and the Architect role) |
| --- | --- | --- |
| Types | Element types, connection types | None; types are managed on the settings pages |
| Elements and ports | List with filters, one element with its ports, shared elements | Create (ports in the same call), edit, change status, end (withdraw or abandon), reinstate or restart, delete; add, edit and delete ports |
| Connections | List (by element, type or status), one connection | Create, edit, change status, end (withdraw or abandon), reinstate or restart, delete, set the outer connections it realises |
| Block diagrams | List, one diagram, the elements and lines it shows, the diagram as text | Create a diagram, and change what it shows by applying an edited text (see below); positions, line routes and view switches are edited on screen |
| State machine diagrams | List, one diagram with all states, transitions and validation issues, Mermaid text, the diagram as text, states list | Create, edit, change status, end (withdraw or abandon), reinstate or restart, delete; add, edit and delete states and transitions; apply an edited text |
| Reports | The seven [reports](./reports-and-interchange.md#reports) | None |

## Reading and changing a diagram as text

For each diagram kind there are three tools of the module: read the diagram as [text](text-view.md) together with its `version`, check an edited text, and apply it. The check changes nothing and answers with problems by line and column, or with every change in order and the removals flagged. The apply quotes the `version` and, when the text deletes or removes anything, `confirm_removals`; it is refused if someone changed the diagram since the text was read. Each change goes through the record's own rules, so the Architect role, the version check and the audit event are the same as on the screen. The check is a `POST`, so a deployment with MCP writes switched off does not offer it.

## Rules an assistant follows

- **Roles and gates.** A change needs the Architect role in the project. A member without it can read and is refused a change, as on the screen.
- **Shared elements.** An element another project or the organisation shares is read only, and only while a grant gives the project access. An end the person may not read appears as a placeholder.
- **Links.** Links to requirements, risks and decisions use the general link tools, not tools of this module.
- **Version check.** An edit quotes the version it read. If someone changed the record first, the change is refused and the assistant reads it again.
- **Delete or end a record.** Withdrawing or abandoning can be undone; deleting cannot. A state machine diagram cannot be made active while its validation reports an error.
- **Not offered.** Sharing collections and grants, symbol upload and the type vocabularies are left to people, because they widen who can read or change the model.

The [agent skill](../../api-integrations/ai-assistants-mcp/agent-skill.mdx) carries the full tool list and the workflow an assistant follows.
