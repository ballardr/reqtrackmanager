---
sidebar_position: 7
---

# Setting up stages and statuses

Stages, workflows, component statuses and the status schedule are four settings under **Project Admin → Workflows and statuses**. Each depends on the one before it, so configure them in this order. Steps 3 to 5 are optional; a project that skips them has one status for the whole stage.

```mermaid
flowchart TD
    A["1. Choose or define a workflow"] --> B["2. Create the stages"]
    B --> C{"Does each component follow its own statuses?"}
    C -- "No" --> E["4. Set the status schedule"]
    C -- "Yes" --> D["3. Turn on component statuses"]
    D --> E
    E --> F["5. Name an owner for reminders"]
    F --> G["Track progress on the Project status page"]
    E --> G
```

## 1. Choose or define a workflow

Open **Stage workflows**. The organisation's workflows are listed with the project's own; **Standard** (Scoping, Review, Approved, Completed, Archived) is always available. Select **New workflow** to add a workflow of the project's own, or hide an organisation workflow the project does not use. Give each status a name and a type (Open, Review, Locked, On hold or Closed); the type decides what entering the status does. In the dialog each status is one line (its order, its name and its type) with a drag handle to change its order and an actions menu to remove it; **Add status** is beside the **Statuses** label, and a status cannot be removed while it is the only one. See [Stages and baselining](../core-features/stages-and-baselining.md#workflows-and-statuses).

| Edit workflow: one line per status, with an actions menu on each |
| --- |
| ![Edit workflow dialog of the Safety-critical delivery workflow listing four statuses from Hazard analysis to Released, each with an order number, a name, a type and an actions menu](../../static/img/screenshots/stage-workflow-editor.png) |

## 2. Create the stages

Open **Project stages**, select **New stage**, enter a name, choose the workflow the stage follows (or select **New workflow** to define one) and select **Add**. The stage starts in the workflow's first status. A stage can change workflow only while it is in an Open status and has no baseline, so choose before work begins.

## 3. Turn on component statuses (optional)

Open **Component statuses** and set the project to **On** (or **Follow the parent project**). Every component then has a track for each stage. For each track you can:

- choose another workflow;
- mark the stage **Not applicable** to the component;
- name an owner (a user or a group), who can then move the track without project administration access.

Leave the setting **Off** when one status for the whole stage is enough; turning it off later keeps the tracks but ignores them.

## 4. Set the status schedule (optional)

Open **Stage schedule**. Enter the expected start and expected end of each status, for the stage or, with component statuses on, for a component's track. These dates feed the Overdue badge on the Project status page and the upcoming and overdue reminders. See [Status schedule and reminders](../core-features/stages-and-baselining.md#status-schedule-and-reminders).

## 5. Name an owner (optional)

In **Stage schedule**, choose the stage's owner (a user or a group). Reminders go to that owner, or for a track to the track's owner first. With no owner they go to the project managers. A person can switch each reminder type off under **Preferences**.

## After set-up

Project members follow progress on the **Project status** page, and the people who own a track move it through its statuses there. See [Project status](../core-features/stages-and-baselining.md#project-status) and [Stages, baselining, and reviews](./stages-baselining-and-reviews.md) for moving a stage through review and approval.
