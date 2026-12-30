---
sidebar_position: 3
---

# Stages and baselining

**Project Admin → Workflows and statuses** shows a project's stage sequence (e.g. Scoping → Development → Hardening). Each stage follows a **workflow**: an ordered list of named **statuses**. Entering a status of type **Locked** (the standard workflow's "Approved"):

- **Baselines** every open requirement still in Draft or Under review status, snapshotting its current version.
- **Locks** those requirements — from this point, they can only change via a [change request](./change-requests.md).

| Project stages |
| --- |
| The stage workflows a project can use, above its own stages and their current status |
| ![Workflows and statuses page of project administration, listing the stage workflows with their number of steps above the project stages](../../static/img/screenshots/project-stages.png) |

## Workflows and statuses

A status has a free-text name and a **type**; the type, never the name, decides what the status does.

| Type | Effect |
| --- | --- |
| Open | Requirements can be edited and reordered. |
| Review | A review deadline and stakeholder responses apply. |
| Locked | Entering writes the baseline and locks the requirements. |
| On hold | Paused or archived, with no special rules. |
| Closed | The stage is complete. |

```mermaid
flowchart LR
    Scoping["Scoping (Open)"] <--> Review["Review (Review)"]
    Review <--> Approved["Approved (Locked)"]
    Approved <--> Completed["Completed (Closed)"]
    Scoping <--> Archived["Archived (On hold)"]
```

Every organisation starts with the **Standard** workflow above. A stage can move to any status of its workflow, in either direction; entering or leaving a Locked status needs the project manager role, because leaving one unlocks the requirements outside the change-request process.

Organisation administrators define more workflows under **Organisation Admin → Workflow → Stage workflows** (for example Scoping, Technical scoping, Review board, Tendering, Awarded, In progress, Completion for outsourced work). Project managers add workflows of their own under **Project Admin → Workflows and statuses → Stage workflows**, and can hide an organisation workflow in the project and add it back later. A stage changes workflow only while it is in an Open status with no baseline. A workflow a stage follows cannot be deleted, and a status a stage is in can be renamed but not removed or given another type.

## Component statuses

By default one status governs the whole stage. A project manager can turn on **Project Admin → Workflows and statuses → Component statuses** so that each component follows its own workflow for each stage (for example an outsourced component through Tendering and Awarded while an in-house component goes straight from Scoping to Done). The setting is **Off**, **On**, or **Follow the parent project**; a project with no setting is Off.

With the setting on:

- Every component has a track per stage, starting in the first status of the stage's workflow. A project manager can choose another workflow for the track, mark the stage **Not applicable** to the component, and name an owner (a user or a group).
- Moving a track into a Locked status approves and baselines only that component's requirements that target the stage; its other requirements and every other component stay editable. Moving into a Closed status completes the track and, if chosen, those requirements.
- The stage's own Locked status approves the requirements of components that have no applicable track for the stage; the others are left to their tracks.
- A project manager or the track's owner can move a track, including into or out of a Locked status. Anyone else sees the track read-only. The project's **Project status** page in the navigation (see [Project status](#project-status)) lists every stage and every component's track, with a filter for the tracks you may move, so an owner who cannot open project administration moves their own track there.
- Progression is advisory: a track can start the next stage at any time, and a badge shows when the previous stage has closed for the component.

```mermaid
flowchart TD
    A["Component track enters a Locked status"] --> B["Approve that component's requirements for that stage"]
    B --> C["Write a baseline labelled with the stage and the component"]
    D["Stage enters a Locked status"] --> E{"Component has an applicable track?"}
    E -- "No" --> F["Approve the component's requirements"]
    E -- "Yes" --> G["Leave them to the component's track"]
```

Turning the setting Off leaves stored tracks in place but ignores them, so the stage governs again.

## Status schedule and reminders

A status can carry an **expected range** (an expected start and an expected end, both calendar dates) under **Project Admin → Workflows and statuses → Stage schedule**. Each stage lists the statuses of its workflow; with component statuses on, a chosen component's own track can be scheduled the same way. The table also shows the actual start and completion of each status and, for a completed status, whether it finished on time, early or late. Moving a stage (or a track) forward out of a status, or into a Closed status, records that status as completed; moving back to a status reopens it.

Reminders are sent once per date, by a daily check:

- **Upcoming:** a status not yet reached whose expected start falls within the **Reminder lead time** (default 7 days; set on the project or follow the parent project).
- **Overdue:** the current status whose expected end has passed everywhere.
- **Completed:** sent as soon as a status that had a range is completed, never to the person who moved it.

The recipient is the stage's **owner** (a user, or every member of a group) or, for a component's track, the track's owner first; with no owner, the review policy's default owner when the organisation sets one, then the project managers. The review policy's reminder lead, when set, replaces the project's reminder lead time. Each type can be switched off per person under **Preferences**. Changing a date sends its reminder again.

```mermaid
flowchart LR
    Plan["Expected range set on a status"] --> Sweep["Daily check"]
    Sweep --> Up{"Starts within the lead time?"}
    Sweep --> Over{"Current status past its expected end?"}
    Up -- "Yes" --> N1["Upcoming reminder, once per start date"]
    Over -- "Yes" --> N2["Overdue reminder, once per end date"]
    Move["Stage or track moves forward"] --> N3["Completed reminder to the owner"]
```

Requirement reports can include the expected end and the start of the target stage's current status.

## Project status

The **Project status** page in the project's navigation helps people keep statuses up to date. It is offered to people with a role in the project once the project uses its stages: it has more than the default stage, or that stage has moved on or has an owner, a review deadline or a schedule, or component statuses are on. With [Governance health](../modules/traceability-governance-module/governance-health.md) on, the page is offered at once and holds two tabs, **Stages** and **Governance health**.

The stages view is a status view, not a planning tool: anyone who can see the project sees, under **Project stages** and, only while component statuses are on, **By component**:

- the **Current status** it is in;
- its **Progress**: the step it has reached in its workflow ("Step 2 of 5", with a small bar; "Completed" once it is in a Closed status);
- the **Current status dates**, the expected start and end of the status it is in now;
- the **Whole stage dates** (for a component, its whole track through the stage), from the earliest expected start to the latest expected end of all the statuses in its workflow (a dash where no date is set: nothing is inferred);
- an **Overdue** badge beside the current status dates when the status is not closed and its expected end is before your own day.

A person who may change stages and statuses also sees a settings (gear) link on the page that opens **Project Admin → Stages and statuses**. A stage notification (a status overdue, a stage moved) opens this page.

| Project status |
| --- |
| Stages and component tracks with their current status, progress and expected dates |
| ![Project status page listing project stages with progress, the current status, its dates, the whole stage dates and an Overdue badge](../../static/img/screenshots/project-status.png) |

In the table each row has two lines beside its name (and, under **By component**, its stage): **Progress** above **Owner**, the **Current status**, and the **Current status dates** above the **Whole stage dates**. The calendar button beside either set of dates opens the expected dates of every status of that stage or track, which are saved together. A component's notes, such as **Customised**, appear under its name with an explanation on each, and a track that does not apply shows **Not applicable** as its status. Every heading sorts, and the **(?)** beside a heading says what it covers. Where the table has too little room, each row is shown as a card, with **Sort by** and **Order** above the list.

Three views of the same rows are offered and the choice is remembered for you: a **table**, a **timeline** (one bar per row on a shared date axis with today marked, the filled part showing progress and a thin line beneath the recorded start to completion) and a **calendar** (below). The table is the accessible alternative and carries the same information in words.

Statuses are changed in place, by the same rules as in project administration:

| Who | What they can do on the page |
| --- | --- |
| Project manager | Move a stage or any track; set the expected dates of every status of a stage or a track |
| Track owner (not a manager) | Move their own track |
| Any other member | Read only |

```mermaid
flowchart LR
    Reads["Stages, tracks and status schedule"] --> Rows["One row per stage or track"]
    Rows --> Table["Table view"]
    Rows --> Timeline["Timeline view"]
    Rows --> Calendar["Calendar view"]
    Table --> Edit["Move a status or set dates in place"]
    Timeline --> Edit
    Calendar --> Edit
```

### Calendar view

| The calendar view: a component's whole range holding the bars of its stages, with an overdue stage outlined |
| --- |
| ![The Project status page in calendar view for December 2026, with green and blue bars for stages and an outlined overdue bar](../../static/img/screenshots/project-status-calendar.png) |

The calendar draws the expected dates on month grids, so overlapping or missing dates can be seen against each other. Each component's **whole range** is a bar with the bars of its stages inside it, over the days they cover; the project's own stages are separate bars. Hover or focus a bar to read its component and stage, status, progress, expected dates and whether it is overdue. Today's day is marked, and an overdue bar carries a warning icon.

| Control | What it does |
| --- | --- |
| **View options** (gear) | Opens **Span** (**Month**, **Quarter** or **Year**), **Show** (**Components and stages**, **Components only** or **Stages only**), the **Stage** filter and **Only tracks I can move**. The gear's name states the current choice and it is outlined when the choice is not the default. |
| **Legend** (information icon) | Opens a list of what each bar and marker means. It is closed until asked for. |
| **Drag to change dates** | A project manager can switch it on (it starts off every visit). |
| **Previous**, **Today**, **Next** | Move by the span. |

A click, or Enter on the keyboard, opens the expected dates of every status of a stage or track, as the calendar button in the table does. With **Drag to change dates** on, the few pixels inside each end of a bar are its edge: drag one to change the start or the end, or drag the rest of the bar to move it, then release to save. The held edge is enlarged and the days it covers are highlighted, so bars that meet can be told apart; Escape abandons a drag. A component's whole range is calculated from its stages, so only a stage or a stage's bar inside a component can be dragged. Rows with no expected dates are counted above the calendar and are not drawn.

## Renaming and deleting stages

Anyone who can create a stage can also rename it inline or delete it. The delete dialog first lists what depends on the stage (requirements, change request proposals, tracks and expected dates) and states a refusal before anything is confirmed. Deleting a stage requires picking another existing stage to reassign everything currently targeting it to — every requirement (and its full history, not just its current version) and every pending change request proposing that stage moves to the one picked. A stage with an approved baseline can't be deleted at all, since that would rewrite a permanent record of what was approved; if it's the project's only stage, there's nothing to reassign to either, so deletion is blocked either way.

## Review deadlines and stage completion

A stage in a Review status can be given a **review deadline**: stakeholders record an explicit approve/reject response before it passes, and if the deadline passes with no rejection, the stage moves to the workflow's next Locked status — silence is treated as approval. An explicit rejection blocks it and leaves it for a manager to resolve manually. A workflow with no Locked status is left alone.

Before the deadline, the project's stakeholders who have not yet responded, and the project managers, receive one **review deadline approaching** notification (7 days ahead by default; the review policy of the organisation can change the lead). Changing the deadline sends it again. A deadline that has already passed is not reminded; the stage is approved automatically as above.

A status the project turned off (for example the Review step, under **Project Admin → Workflows and statuses**) is shown unavailable in the status picker of a stage and of a component's track, so only moves the project allows are offered. An organisation can also require a stage workflow through a governance profile: new stages then start in it and the project cannot hide it.

A project's [baseline policy](../modules/traceability-governance-module/baseline-policies.md) can add checks that must pass before a stage enters a locked status: a failing check refuses the baseline, nothing is approved or locked, and the page lists every record and check at fault.

Once a stage's work is delivered, a project manager moves it to a Closed status, optionally marking every approved requirement targeting it as completed.

## Where this fits

See [Change requests and baselines](../concepts/change-requests-and-baselines.md) for what a baseline is and why it exists, [Workflows → Setting up stages and statuses](../workflows/setting-up-stages-and-phases.md) for the order in which to configure them, and [Workflows → Stages, baselining, and reviews](../workflows/stages-baselining-and-reviews.md) for the end-to-end task walkthrough.
