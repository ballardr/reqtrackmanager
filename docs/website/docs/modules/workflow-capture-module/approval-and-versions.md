---
sidebar_position: 5
---

# Approval, revisions and versions

A workflow is **Draft**, **Under review**, **Approved** or **Withdrawn**. Other workflows, reports and readers rely on an Approved workflow, so it is read-only: it changes only through a revision, and the approved version stays in use until the revision is approved. The rules that apply to every record type with an approval step are on [Lifecycles](../../core-features/lifecycles.md#workflows-approved-is-read-only); this page describes how a workflow moves.

```mermaid
flowchart LR
    D["Draft"] -- "Submit for review" --> R["Under review"]
    R -- "Approve (approver)" --> A["Approved<br/>read-only"]
    D -- "Approve, when Under review is off" --> A
    R -- "Return to draft" --> D
    A -- "Start revision" --> V["Draft revision<br/>approved version in use"]
    V -- "Submit and approve" --> A
    V -- "Discard revision" --> A
    A -- "Withdraw, with a reason" --> X["Withdrawn"]
    X -- "Reinstate" --> A
    X -- "Restart" --> D
```

## Moving a workflow

The lifecycle track in the header shows the steps and offers one move, **Promote**. Every other move (Return to draft, Withdraw, Reinstate, Restart) is a row of the actions menu.

- **Approval is always required.** A workflow becomes Approved only through a Workflow Approver (a project manager or an organisation administrator satisfies the role) or a person an approval policy names. Whether the person who made the workflow may approve it follows the platform's *approval separation* setting; where they may, the page shows a **Self-approved** badge.
- **Under review is optional.** A project can turn the step off in its lifecycle settings, where the organisation permits it, and a Draft then moves straight to Approved; the approval is kept.
- **Submitting and approving run the [flow check](./flow-check.md)** and are refused while it reports an error. A refused move opens the list of problems.
- **An AI assistant** approves only where the project's and the organisation's *AI approvals* settings are on; see [AI assistant (MCP) integration](./mcp-integration.md).
- **Organisation workflows** are approved by Organisation Workflow Approvers and keep the full path through Under review.

## Approved is read-only

An Approved workflow shows a notice with one action, **Start revision**. The server refuses every other change to its content, settings, files and type with a message that names *Start revision*, whichever way it is requested (screen, API or MCP). Its owner, tags, components, links, comments and attachments can still change, and it can be withdrawn. **Restore** and **Publish to organisation** into an Approved workflow start a revision themselves.

![The Details tab of an Approved workflow: the lifecycle track, the Start revision notice and the version pill](../../../static/img/screenshots/workflow-details.png)

**Start revision** returns the workflow to Draft while the approved version stays in use. Readers, reports and every workflow that calls it keep seeing the approved version until the revision is approved. The list shows the workflow as **Approved** with a **Draft revision** or **Revision under review** marker; the Status filter, sort and export read the same status, so a filter for Approved finds a workflow that is being revised. **Discard revision** puts the live content back to the approved version; steps made only in the revision are removed, and a step with links or comments is asked about first.

A workflow whose content a later rule refuses, such as a called workflow withdrawn since, stays Approved and is marked **No longer valid**; the mark opens the problems. Start a revision to correct them.

## Changes during review

A workflow that is Under review can still be changed and stays Under review, so it is approved as it then stands, and an approval made from a page opened before the change is refused until the page is reloaded. The **Review** card of [Workflow settings](./workflow-types-and-settings.md) can **guard** this: a changed workflow shows **Changed since submission**, and where a separate approver is required, nobody who changed it during the review may approve it.

## Versions

Each move, each **Save version** and each restore, import, copy and publish keeps a copy of the whole workflow. The **Version N** pill beside the title lists the current content and the kept versions; choosing one shows it, read-only, in every tab, with a notice that says what it is (the version in use or a kept version), who made it and when, and **Return to current** as the way back. The flow check, the downloads and the Blueprint markers all follow the version shown.

In the list, a workflow with kept versions has a chevron. Opening it draws the versions as a tree under the workflow; each row opens the workflow at that version, and the version in use carries an **In use** marker.

![The Workflows list with one workflow expanded to show its kept versions](../../../static/img/screenshots/workflow-list.png)

| Event | Recorded when |
| --- | --- |
| Saved | A person chooses **Save version** |
| Submitted for review, Returned to draft, Approved, Withdrawn, Reinstated, Restarted | The move is made; the approval names the approver |
| Before a restore | Immediately before a version is restored |
| Imported from a BPMN file | A BPMN file creates the workflow |
| Copied from a workflow | **Copy workflow** creates it |
| Published to organisation, Published from a project, Before publishing again | The workflow is [published](./reuse-and-replacement.md#publishing-to-the-organisation) |
| Discarded revision | A revision is discarded |

**Restore version as draft**, a row of the actions menu while a version is shown, makes that version the live content as a Draft (a revision, for an Approved workflow). A step removed since is revived with its code, and links removed with it are not brought back; the confirmation says so. The audit trail records the restore with the version numbers, never the content.
