---
sidebar_position: 7
---

# Reusing and replacing workflows

A workflow can carry out another, be shared with the organisation, be copied as the start of a new design, and replace the workflow it improves. Each move is explicit: nothing links, withdraws or publishes on a person's behalf without being chosen.

```mermaid
flowchart LR
    A["Workflow A"] -- "step calls" --> B["Workflow B (Approved)"]
    P["Project workflow"] -- "Publish to organisation" --> O["Organisation workflow<br/>(Draft copy)"]
    S["Workflow"] -- "Copy workflow" --> C["New draft<br/>fresh step codes"]
    C -. "Replaces" .-> S
    C -- "approved" --> X["Source withdrawn<br/>(Superseded, unless called)"]
```

## Calling another workflow

A step's **Calls** field names the workflow carried out as that step. The step is drawn as a call activity, and the called workflow lists the step under **Used by**.

| The caller is | It may call |
| --- | --- |
| A project workflow | A workflow of its own project, any organisation workflow of its organisation, and a workflow in any project of the same project tree (ancestors, descendants and relatives sharing a root) that the reader may open |
| An organisation workflow | Other organisation workflows only, because an organisation item must not depend on one project's private content |

- **Only an Approved workflow can be called.** A draft that was never approved cannot, and a workflow with a revision pending counts as Approved, because its approved version is served.
- **No loops.** A call that would lead back to the caller is refused when saved, and the flow check reports one that arises later.
- **Only a task without child steps can call a workflow.**
- **A called workflow cannot be withdrawn or deleted while it is called.** The **Used by** list names the callers the reader may see and counts the rest.
- **Visibility is checked at every hop.** A reader who cannot open a called workflow, including through a token limited to other projects, sees a locked reference that names nothing, and a target outside the allowed set is refused with the same answer as a missing one.
- A step opens the workflow it calls, and the page offers a link back to the caller.

## Publishing to the organisation

**Publish to organisation**, in the actions menu of a project workflow, makes an independent organisation workflow from a project's. The person needs to view the project workflow and to author workflows at organisation level. A preview shows what is copied and what an organisation workflow cannot keep, and nothing is written until it is confirmed.

| Choice | Options |
| --- | --- |
| Content | **Approved content** (the version in use) or **Draft content** (the workflow as it stands) |
| Where an organisation copy already exists | **Update the organisation copy**: its content is replaced, its earlier content is kept as a version and it returns to Draft. Or **Create a new organisation workflow** |
| A step that calls a project workflow | **Call the organisation copy**, or **Publish without the call** (the step is copied with no call) |
| Steps the replacement drops that have links or comments | **Keep them**, or **Delete them and their links** |

- The copy arrives as **Draft**, so the organisation's flow check and approval apply before anyone can rely on it. Where a separate approver is required, the person who published it may not approve it.
- Links, comments, other attachments and the project's own actors are not copied; a lane keeps its name and loses a project actor, and organisation records are kept. The preview states that every organisation member who can open the module can read the result.
- The copy shows **Published from**, and the source lists its **Organisation copies**. Editing either never changes the other, and deleting the source never blocks anything.
- One audit event records the source, the copy and counts, never content.

## Copying a workflow

**Copy workflow** makes a new Draft from another workflow's lanes, areas, stages and steps, with fresh step codes. Links and comments are not copied; the tags and the component and category places are. The dialog takes a title (empty means the source's title followed by *(copy)*) and, where the source has a draft revision, whether to copy the **Approved content** or the **Draft content**. Every other kind of record is copied from its own page; see [Copying a record](../../workflows/copying-a-record.md). For a project workflow the dialog also offers **Replaces this workflow**, unchecked by default so a copy kept as a variant is the default.

## Replacing a workflow

A workflow can state that it **replaces** others of the same project, from **Replaces…** in its menu or the copy dialog; the other side reads **Replaced by**. The link is a *Supersedes* link in the Links panel.

- When the replacing workflow is approved, each replaced workflow is **withdrawn** by that approval, with the reason Superseded (a replaced workflow still being drafted is abandoned with the reason Replaced).
- A replaced workflow is **not** withdrawn while another workflow calls it, or when the approver may not withdraw it. The approval stands either way, and the result of each withdrawal, with its reason, is recorded.
- If the replacing workflow is already Approved when the link is made, the withdrawal happens at once.

## Related records

**Related records**, in the actions menu, lists the Pain Points, Risks and other records linked to a source workflow and to its steps, as far as the reader may open them. The source is by default the workflow this one replaces, and any workflow of the project can be chosen. Each row shows the step it is linked to and where this workflow already addresses it.

Nothing is linked by opening the panel. **Link to workflow** or **Link to step** (chosen once for the panel) makes an *Addresses* link from this workflow or one of its steps to a Pain Point or Risk. Only what the workflow really addresses should be linked: a pain point with no link is reported as "No addressing link recorded", never as unsolved.

## Comparing workflows

**Compare**, in a workflow's actions menu, shows two to four workflows, or versions of workflows, side by side. For each: its status, **Version** (the one in use unless another is chosen), purpose, description, step count, BPMN and Service blueprint pictures, and the Pain Points linked to it. Each heading opens the workflow, and each picture can be downloaded. The first workflow is the baseline the others are read against, with no meaning beyond the order. The same comparison is available as the **Workflow comparison** [report](./reports-and-export.md).

![The Compare page with two workflows side by side](../../../static/img/screenshots/workflow-compare.png)
