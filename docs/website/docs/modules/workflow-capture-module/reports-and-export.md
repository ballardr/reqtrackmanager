---
sidebar_position: 10
---

# Reports and export

```mermaid
flowchart LR
    W["Workflows and steps"] --> R["Five reports"]
    W --> L["List actions: Export and Import"]
    W --> D["Drawings: BPMN, SVG, PNG"]
    W --> B["Project and organisation bundles"]
```

## Reports

The five reports are on the Reports page of a project, and each is also an [MCP tool](./mcp-integration.md). Each covers the workflows the reader may open, names records by code, and states what was recorded rather than what is right: "No requirement linked" is a statement about links, not a defect, because some steps are deliberately free.

| Report | Answers |
| --- | --- |
| **Workflow comparison** | Two to four workflows (or versions) side by side: details, lanes, steps, failure paths, and a matrix of the Pain Points linked to any of them with where each workflow records addressing them |
| **Steps with no requirement** | Each activity with the Requirements linked to it, and the steps with none |
| **Pain points by step** | The Pain Points linked to workflows and steps, with where each is linked |
| **Workflows with unlinked steps** | The activities that have no link to any record |
| **Workflows relying on the default failure mode** | The activities that depend on a workflow's default failure mode for want of a failure path |

The four coverage reports take **Workflow** (a code such as `WFL-001`, or a title) and **Include archived**. The comparison takes **Workflows** (comma-separated codes or titles, in the order to show them; `WFL-001@2` reads version 2) and **Lane labels**, and is also opened from the workflow list; see [Reuse and replacement](./reuse-and-replacement.md#comparing-workflows).

## List export and import

The workflow list and the **Steps** card offer **Export** (CSV, PDF, Word) and **Import** (CSV) in the list actions menu. Export follows the list's filters.

- The exported CSV is the import file. A row with a `code` updates that record; a blank `code` creates one; an unknown code is a row error.
- A workflow's status is exported and never imported; moving a workflow is a lifecycle action. An imported workflow is a draft.
- A step is placed by its workflow's code and, for a nested step, its parent step's code. A blank lane or stage continues the previous step's, as in the outline. A step's number is exported and never imported, because moving a step renumbers it.
- Import shows a preview of creates, updates and row errors before anything is applied; invalid rows come back as an error CSV.

## Drawings

**Export** on the BPMN tab gives a BPMN 2.0 file, SVG or PNG; on the Service blueprint tab, SVG or PNG. The server draws them from the stored workflow, so they match what was saved, and a download takes the version shown in the version control. A lane's actor is written by name only where the organisation's personal-data policy and the reader's export permission allow it; otherwise by code.

## Project and organisation bundles

A project export carries each workflow with its lanes, areas, stages, steps, flows, hidden views, versions, attachments, tags, places, comments and the links among these records, the module's settings and the workflow type lists. The organisation export carries the organisation's workflows and settings.

- An imported workflow is always a draft with no version served, whatever its state in the file; it is submitted and approved where it arrives, through that place's flow check and approval gate.
- Codes are information only; an import numbers records afresh.
- A call to another project's workflow does not travel. A lane's actor whose record did not arrive is left out with a warning, and a workflow type with no match by name in the target list is cleared with a warning.
- A template project copies its workflows as fresh drafts, without comments or versions.
