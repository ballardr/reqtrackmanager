---
sidebar_position: 1
---

# Steps and the outline

A workflow is written as an ordered, nested list of steps. The **Details** and **Outline** tabs hold everything a person types; the [BPMN](./bpmn-view.md) and [Service blueprint](./service-blueprint.md) tabs draw the same steps.

## Creating a workflow

**Workflows → New workflow** opens the form.

| Field | Meaning |
| --- | --- |
| Title * | The workflow's name |
| Type | What kind of workflow this is, from the list the organisation and the project keep; required where the [type rule](./workflow-types-and-settings.md#the-type-rule) says so |
| Owner | The person or group accountable for keeping the workflow accurate |
| Purpose | The outcome the workflow is meant to achieve, in a sentence or two |
| Description | The written account of how the work is done |
| Advanced options | Closed by default: lane labels, line names, connection routing, boundary event symbol and position, and the default failure mode; the same choices are on the [Configuration](./configuration.md) tab |

The form can also link the new workflow to other records and give it tags, components and external references. A workflow is created as a Draft; there is no *Save and activate*, because approval needs an approver.

![The New workflow dialog with Advanced options open](../../../static/img/screenshots/workflow-new.png)

## The Details tab

The Details tab shows the purpose, default failure mode, type and owner. Where they apply it also shows **Published from** and **Organisation copies**, **Replaces** and **Replaced by**, and **Used by** (the steps of other workflows that call this one); see [Reusing and replacing workflows](./reuse-and-replacement.md). A workflow's attachments, links, comments and activity are on the same page.

![The Details tab of an approved workflow, with the version control beside the title and the lifecycle track above](../../../static/img/screenshots/workflow-details.png)

## The Outline tab

Each row is a step. A step that has child steps shows a chevron that opens them.

| Column | Meaning |
| --- | --- |
| Grip | Drag a row, or press **Space** on the grip and use the arrow keys, to move it. Right and Left change its level. A row with nowhere to move has no grip |
| Flow | A branch graph drawn beside the rows: each step is a dot, the main line joins a step to the one below it, and a connection that skips ahead or returns runs in a lane to the side. Solid is on completion, dashed on failure, dotted a message or association |
| Step | The step's number in the outline (`2.1`). It is read-only and changes when steps move, so name a step to a colleague by its number or its code |
| Name | The step's name, with its code |
| Waits for | What an event waits for |
| Pool, Lane, Stage | Where the step sits |
| Calls | The workflow the step carries out |
| Description | The step's description |

The column chooser hides any column except Name. Code, Type and Stage are hidden by default, and a workflow whose steps all share one pool or lane hides that column. The Flow column is available only while the steps are sorted by Step, ascending, because it follows the order of the outline.

![The Outline tab: steps with their numbers, the flow graph, lanes and stages](../../../static/img/screenshots/workflow-outline.png)

A row's menu offers **Edit step**, **Add step below**, **Add child step** (not for a step that calls a workflow) and **Delete step**. **New step**, above the list, opens the new step form; a column chooser beside it hides columns. Choosing a step's name opens the step panel.

## The step panel

| Field | Meaning |
| --- | --- |
| Name * | The words in the step: the label of its BPMN shape and the words in its blueprint box |
| Type | See [Step types](#step-types) |
| Pool, Lane, Stage | Choose one, or type a name to add it. Left empty, the step continues in the pool, lane and stage of the step above (or of its parent) |
| Trigger, Waits for, Flow role | For an event only: what it waits for, in words (`Lab result received`, `3 days`), and what it does to the flow; see [Events](#events) |
| Description | What happens, who is involved and what it needs |
| Calls | The workflow carried out as this step; see [Reusing and replacing workflows](./reuse-and-replacement.md#calling-another-workflow) |
| Comes from, Goes to | The connections reaching and leaving the step. Each shows its **Reason** (on completion, on failure, on message, associated with), the **Step** at the other end and an optional **Condition**. A connection the order implies is marked **Implied** and offers **Make explicit** |

Deleting a step with child steps asks whether the children **move up one level** or are **deleted with the step**; a step with links or comments is asked about again when the change is saved. The panel also carries the step's tags, links and comments, so a requirement or pain point can be linked without leaving the picture. A step is reached directly at its own address and from a link in any other record's Links panel.

![The step panel opened over the outline](../../../static/img/screenshots/workflow-step-panel.png)

### Step types

The type chooser lists a short **common** list first and every other type under **More types**; hovering a type shows what it means. The common list is a [setting](./workflow-types-and-settings.md#common-step-types) of the organisation and of each project.

| Group | Types |
| --- | --- |
| Tasks | Task, User task, Service task, Manual task, Send task, Receive task, Script task, Business rule task |
| Events | Event |
| Gateways | Exclusive, Parallel, Inclusive, Event-based and Complex gateway |
| Containers | Transaction, Ad-hoc sub-process |
| Notes | Data object, Annotation |

A step that calls a workflow is drawn as a call activity, and a step with child steps as a sub-process, so neither is a type of its own.

### Events

An event is one type. Whether it is drawn as a **start**, **intermediate** or **end** event follows from its connections, so it is never typed. **Flow role** covers what the order cannot say:

- **Automatic**: the order decides; the first step of a process starts it and the last ends it.
- **Starts the flow here**: a further entry to the process, with no connection from the step above.
- **Ends the flow here**: the flow ends at this event wherever it stands, with no connection to the step below.

A **trigger** (None, Message or input, Timer, Condition) is a marker inside the event's symbol and never changes how it is drawn.

## Connections

Consecutive steps are connected in order, and the outline marks those as **Implied**. A step is connected to the step below it unless it is an end event, has a connection of its own leaving it, or the step below is the target of a connection. Anything else is stated explicitly, as a connection of one of four kinds:

| Kind | Reason shown | Use |
| --- | --- | --- |
| Sequence | On completion | The next step |
| Failure | On failure | The route taken when the first step fails |
| Message | On message | Information passed between participants |
| Association | Associated with | A note or data object belongs to a step |

A connection can carry a label, such as the condition under which it is taken. The new step form's **Comes from** and **Goes to** fields place the step and store the connections a branch, failure path or message needs in one request. An implied connection can be made explicit from the step panel.

## Saving

All views edit one local copy of the workflow. **Save**, **Undo**, **Redo** and the [flow check](./flow-check.md) are above the tabs and cover every view. **Auto-save** (a personal setting that applies to every workflow, the System Architecture diagram editors and the overview editor) saves a few seconds after editing stops; with it off, changes are kept in the browser as a draft until **Save**, and **Discard changes** puts the saved content back. Only the differences are sent, each with the row version of the record, so two people editing at once are told, never overwritten. An [Approved](./approval-and-versions.md) workflow is read-only until a revision is started.

```mermaid
flowchart LR
    Outline["Outline"] --> Local["Local content<br/>with Undo history"]
    BPMN["BPMN"] --> Local
    Blueprint["Service blueprint"] --> Local
    Config["Configuration"] --> Local
    Local -- "Save: differences only" --> API["Steps, lanes, areas,<br/>stages, connections"]
```
