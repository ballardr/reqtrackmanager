---
sidebar_position: 4.6
---

# Copying a record

**Copy** starts a new record from an existing one, so you do not retype its content. It is a row of the record's **actions** menu on the record's page, and it is offered for every kind of record that can be copied.

```mermaid
flowchart LR
    S["Source record"] --> C["Copy"]
    C --> N["New draft record<br/>new code, title + ' (copy)'"]
    N --> O["Open the copy from the confirmation"]
```

Reading the diagram: choosing **Copy** creates the new record at once and you stay on the source's page. The confirmation names the copy by its code and offers **Open**.

## What a copy carries

| Carried | Not carried |
| --- | --- |
| The content you edit: title or name, description, rationale and the other fields of the record | Comments and subscribers |
| Tags | Links to other records and external references |
| Components and categories (places) | Review dates |
| A diagram's layout, notes and toggles; a state machine diagram's states and transitions; a workflow's lanes and steps | Status, approval and versions |

The copy is always a **new draft** at the first status of its kind, with its own code, whatever the source's status. A record whose kind has an approval step goes through that approval again; copying never carries an approval across. Link the copy and take it through its own states as you would any new record.

## Who can copy

You can copy a record when you may create records of that kind in the project. If you may not, the **Copy** row is not shown. Copying uses the same checks as creating a record, so a content limit (a title that is too long once " (copy)" is added, for example) is reported and nothing is stored.

## Copying against another record

A **change request** and a **traceability exception** can be copied for a different record. **Copy** opens a small dialog with one field, the code of the requirement (for a change request) or of the record (for an exception) the copy is raised against; leave it empty to keep the original's. A change request copy is checked like a request raised manually, so the requirement must be approved. The copy is a draft: it is submitted and decided afresh, and the original's votes, tasks, comments and decision are not carried.

## Records that cannot be copied

A record that exists only as part of another record (a workflow step, a state of a state machine diagram) is copied with its parent. A record that is derived from a standard (a project's compliance requirement and its assessments) has no Copy row, because there is one per assigned clause.

## Workflows

A workflow keeps its own **Copy workflow** row, which opens a dialog with the choices a workflow copy has; see [Reuse and replacement](../modules/workflow-capture-module/reuse-and-replacement.md).

## Diagrams

A block diagram copy also carries its boxes' places, connections drawn between them, boundaries, notes and toggles. An element that is archived, or that you may not read, is left out together with the connections and notes that depend on it; the copy of a diagram whose scope is archived is refused.

## Copying with the AI assistant

The `copy_record` tool copies any copyable record by its record type and code, with the same rules and the same carried content; its `overrides` argument points a change request or an exception at another record. See the [overview of AI assistants and MCP](../api-integrations/ai-assistants-mcp/overview.md).
