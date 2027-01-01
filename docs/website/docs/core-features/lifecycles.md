---
sidebar_position: 7
---

# Lifecycles

Records such as Pain Points, Decisions, Strategies and Risks move through **states**: a Decision is Draft, Under review and Approved. A project can turn off the **optional** states it does not use, and an organisation can **require** states so no project turns them off.

```mermaid
flowchart LR
    D["Draft"] --> U["Under review (optional)"] --> A["Approved"]
    D -. "Under review turned off" .-> A
```

## What can be turned off

| Record type | Optional states |
|---|---|
| Open Question | Investigating |
| Decision | Under review |
| Strategy (every type) | Under review |
| Guiding Principle | Under review |
| Risk | Treatment planned, Treatment in progress |
| Enhancement request | Under review |
| Requirement | Under review |
| Workflow | Under review |
| Project stage, Component stage | Review (the type of status; a workflow's own status names are unchanged) |
| Element, Connection, Diagram, State machine diagram (Architecture) | Under review |
| Compliance requirement assessment | Pending approval (the submit-for-approval step) |

A start state, an end state, a state outside the main path (Rejected, Withdrawn, Abandoned) and an **approval** state (Approved or Active) are never optional. With the review step of a Decision turned off, it goes from Draft to Approved through the same approval dialog, and only a person who holds the approval permission can do it.

## End states: how a record leaves its path

Every record type ends in one of a few standard kinds, whatever the type's own state names are. The kind sets what the record can still do, so a list, a badge and a report say the same thing for every type.

| End state | Meaning | Typical records |
|---|---|---|
| Approved or Active | In force and locked or governed | Requirement, Decision, Strategy, Workflow |
| Completed | Its work is done | Pain Point, Risk, Enhancement request, Open Question |
| Withdrawn | A record that was in force is taken out of force, with a **reason** | Every record that has an Approved or Active state |
| Abandoned | A record dropped while it was not in force, with a **reason** | Every record with a Draft or Under review state |
| Rejected | Decided against | Decision, Pain Point, Risk, Enhancement request, Architecture records |

```mermaid
flowchart LR
    W["Draft or Under review"] -->|"Abandon, with a reason"| X["Abandoned"]
    W -->|"Approve"| A["Approved"]
    A -->|"Withdraw, with a reason"| D["Withdrawn"]
    D -->|"Reinstate, inside the reinstate window"| A
    D -->|"Restart: a new draft with the links"| N["New draft"]
    X -->|"Restart: the same record"| W
    R["Rejected"] -->|"Restart: the same record"| W
```

- **Withdraw** and **Abandon** are rows of the record's actions menu, and each opens one dialog. Choose a **Reason**, add a **Note** and, for **Superseded** or **Replaced**, name the record that replaces it; for a type that has a **Supersedes** link (Decisions, Strategies, Guiding principles and Workflows), the replacing record is also linked to it with that link, so it appears in the Links panel of both records. **Revoked** takes back an approval and needs a note. Withdraw is offered only for a record in force, and Abandon only for a record that is not.
- The reasons for Withdraw are **Superseded**, **Retired**, **Revoked** and **Other**; the reasons for Abandon are **Not needed**, **Replaced**, **Inactive** and **Other**. An organisation administrator can add names for them (for example "Obsolete" as a Retired reason) under **Organisation administration, End reasons**, and a project can hide, restore or add reasons of its own under **Project administration, End reasons**. Ended records are out of the default lists, which open on open records only.
- A withdrawn or abandoned record is frozen, and its page says how it ended (for example "Withdrawn (Retired)") with the note and, for a withdrawn record, the date until which it can be reinstated.
- A list leaves Withdrawn and Abandoned records out. Tick **Show ended** to add them, or set **Status** to Withdrawn or Abandoned to list only those; an export follows the same filters.
- Each link that points at a record that ends (Withdrawn, Rejected or Abandoned) is [marked for review](links-and-traceability.md#links-to-records-that-left-force).
- **Reinstate** returns a withdrawn record to Approved with a comment, and is offered only inside the **reinstate window**. **Restart** of a withdrawn record makes a **new draft copy** with its own code that carries the content, tags, places and every link; the withdrawn record stays as it was and names the copy as its successor.
- The **reinstate window** is set under **Reinstate window**, beside **End reasons**, as a number of days, **Never** or **No limit**. The shortest window set by the organisation, the project (or its nearest parent project) or a governance profile applies, so a project can shorten the organisation's window but not lengthen it; with none set the default is 7 days.
- A Rejected or Abandoned record is restarted with **Restart**, which returns the same record to its first state; a Completed record is returned to work with **Reopen**, which names the state it returns to.
- A Compliance requirement assessment cannot be abandoned: mark the requirement not applicable instead.

## Inactive records: reminders and automatic abandon

A draft or a record under review that nobody touches stays open and hides the real work. An **inactivity threshold** reminds the owners, and can abandon the record automatically, once it has had no activity for a number of days. It is off until a threshold is set.

```mermaid
flowchart LR
    I["No activity for the<br/>reminder threshold"] --> R["Reminder to the owners<br/>(and approvers of a record under review)"]
    R --> W{"Activity?"}
    W -->|yes| S["The count starts again"]
    W -->|no, and the abandon threshold passed| A["Abandoned automatically<br/>with the reason Inactive"]
    A --> T["Restart returns the record to a draft"]
```

- **Activity** is any change by a person: an edit, a new version, a move, a comment, a link made or removed, an attachment, a tag, or **Still needed**. Opening a record is not activity, and neither is anything the product itself does.
- **Still needed** is a row of the record's actions menu. It is offered to a person who may abandon the record, its creator and its owners, and it records that the record is still wanted, which starts the count again.
- A threshold is a number of whole days **Remind after** and, optionally, **Abandon after**, which must be later. It is set for one record type or for every record type, under **Lifecycles, Inactive records** in Organisation administration and Project administration, and in a governance profile's **Lifecycle and review** tab. The shortest threshold set by the organisation, the project (or its nearest parent project) or a governance profile applies, so a project can shorten a threshold but not lengthen it. The group lists the thresholds in force with the source of each.
- The reminder is sent once for each period of inactivity, as a notification to the record's owners (a user, or every member of a group) and, for a record under review, to its approvers. A threshold can also post the reminder as a comment by the **System** user, which never counts as activity.
- The automatic abandon always follows a reminder sent at least a day earlier, so a threshold switched on over old records first reminds. The record is abandoned with the reason **Inactive** (or an organisation reason of the Abandoned kind that the threshold names), the history names the thresholds and the source that decided them, and the owner is notified.
- Only records in a working state are affected. An approved, completed or ended record is never inactive, and a record type that cannot be abandoned (a Compliance requirement assessment) is reminded only. Template and archived projects are not checked.
- [Governance health](../modules/traceability-governance-module/governance-health.md) counts the inactive records for each record type that has a threshold.

## Turning a state off in a project

A project administrator opens **Project administration, Lifecycles**. The page lists the record types that differ from using every state; **Add record type** lists another. Each lists its optional states with a checkbox; clear one and the record moves past it. The track under the type shows the path that results. Changes take effect when you choose **Save** in the heading of the group, which stores every type you changed together.

| Project Admin → Lifecycles: optional states per record type, each with its track |
| --- |
| ![Lifecycles page with the Allow skipping steps rule, a Use Under review checkbox for Requirements kept by a governance profile, the resulting track of states, and the Inactive records and Approval sections](../../static/img/screenshots/project-admin-lifecycles.png) |

- A record that already sits in a state you turn off can still be opened, edited and moved on. Turning the state back on restores it.
- **Risks:** a step that is passed over still applies its checks. Moving a risk from Assessed to Mitigated with Treatment planned turned off still needs an owner and a treatment strategy.
- A nested project that has no choice of its own uses its parent project's choice and says so. Its first change becomes its own choice.

## Requiring a state in an organisation

An organisation administrator opens **Organisation administration, Lifecycles**, where one **Rules** table has a row for the ban on skipping steps (**All record types**) and a row for each record type with a rule, adds a type with **Add record type**, selects **Require** beside a state in the type's row, and chooses **Save** in the heading of the table. One **Save** stores every row that was changed; if a row is refused, a message names it, the rows before it are stored, and it and the rows after it stay in the table to be saved again. No project of the organisation can turn it off, and a project that had turned it off uses it again from then on; its records are not changed. The project's row shows **Required by the organisation** and cannot be edited.

| Organisation administration → Lifecycles |
| --- |
| ![Organisation Lifecycles page with the Rules table for skipped steps, the Inactive records thresholds and the Approval table with its Separate approver setting](../../static/img/screenshots/org-admin-lifecycles.png) |

To let one project keep its own choice, open the row's actions menu, select **Exempt a project**, choose the project and, if its nested projects are exempt too, **Include nested projects**. The **Exempt projects** column lists the exempt projects of the row. **Remove an exemption** in the same menu makes the requirement bind the project again. Both, and **Remove record type row**, take effect at once and need no **Save**.

An organisation can also require states, forbid skipping steps and require a stage workflow through a [governance profile](../modules/traceability-governance-module/lifecycle-and-approval-policies.md#lifecycle-policy), which can be Enforced, a Default or Opt-in, and a project's page names the profile behind each requirement.

## Skipping steps on one record

Sometimes one record needs to move past steps the project keeps on, without changing the project's settings. Skipping is **off by default**.

1. A project administrator selects **Allow skipping steps** under **Project administration, Lifecycles**, then **Save**.
2. On the record, open the actions menu and select **Skip steps…**, choose the later step (each option names the steps it passes over) and give a **Reason**.

```mermaid
flowchart LR
    D["Draft"] -.->|"skip, with a reason"| A["Approved"]
    D --> U["Under review"] --> A
```

- You can skip a step only if you could carry out that move yourself, and you still need the permission and comment of the step you move to. For example, you can move a Decision to **Approved** only if you hold the approval permission.
- A skip never passes an **approval** step or a step the **organisation requires**. An approval step can be the destination, never a step passed over. The **Concluded** step of an options comparison is never passed over either, because approval needs a stored conclusion.
- The history names the steps skipped and shows the reason. The MCP server does not skip steps; a refused move lists the steps that are allowed.
- An organisation administrator can select **Do not allow skipping steps** under **Organisation administration, Lifecycles**, then **Save**, which locks every project's switch ("Not allowed by the organisation"). In the row's actions menu, **Exempt a project** lets a project, and optionally its nested projects, skip steps again.

## Who may approve: the creator or another person

Some steps need an approval: a change request, a requirement, a Decision, a Risk acceptance, a Compliance requirement assessment, a Pain Point acceptance, a Strategy (of any type) or Guiding Principle, and a workflow. By default the person who created a record may approve it if they hold the approval permission, so a team of one can work. The record then shows a **Self-approved** badge, and the history records the approval as made by its creator.

A **traceability exception** is stricter, because it waives a rule. Of the people who raised or requested it, only an organisation administrator may approve it, and always with a comment. The same settings can require another person even of an administrator.

A project administrator can change this under **Project administration, Lifecycles, Approval**. Each record type with an approval step has three choices:

| Choice | Meaning |
|---|---|
| Default | The creator may approve without a comment. A nested project follows its parent project. |
| Submitter may approve, with a comment | The creator may approve, and each such approval needs a comment. |
| Separate approver required | The creator cannot approve. Another person who holds the approval permission must approve, and the next step shows a lock with the reason. |

An organisation administrator can select **Required for every project** under **Organisation administration, Lifecycles, Approval**, in the type's row, then **Save**. No project can relax it, and the project's row shows **Required by the organisation**. **Exempt a project** in the row's actions menu lets one project (and optionally its nested projects) choose again. A project's own choice is kept while the requirement applies and returns when it is removed.

- The rule applies to the application, the API and the MCP server alike.
- Turning on a separate approver does not change approvals that were already given.
- Approving several requirements together through a stage baseline applies the rule to each requirement. If one was created by the person baselining and a separate approver is required, the baseline is refused.

The choices of a page's **Approval** table are stored together with its **Save**. The table of both pages starts with an **All record types** row, whose choice applies to every record type with no row of its own. **Add record type** gives a type its own row, which then replaces the general one for that type; **Remove record type row** in the row's actions menu returns it to the general rule.

## Workflows: Approved is read-only

A workflow (Workflow Capture) is Draft, Under review or Approved, and is Withdrawn once taken out of force. Approved always needs an approver. **Under review** is optional: a project can turn the step off under its lifecycle settings, and a workflow then moves from Draft straight to Approved.

```mermaid
flowchart LR
    D["Draft"] -->|"submit"| R["Under review"] -->|"approver"| A["Approved<br/>(read-only)"]
    D -->|"Under review turned off, approver"| A
    R -->|"edit"| R
    A -->|"Start revision"| V["Draft revision<br/>(approved version still in use)"]
    V -->|"discard revision"| A
```

- An Approved workflow cannot be changed. The page shows it read-only with one action, **Start revision**; the server refuses every other change (content, settings, files, restore, publish, import) with a message that names it. Its owner, tags, places, links, comments and attachments can still be changed, and it can be withdrawn.
- Starting a revision returns the workflow to Draft while the approved version stays in use, and approving the revision replaces it. **Restore** and **Publish to organisation** into an Approved workflow start a revision themselves.
- A workflow can call only a workflow that has been approved.

- Submitting and approving run the **flow check** and are refused while it reports an error. Each activity needs a failure connection, or the workflow needs a **default failure mode**; a connected process needs one start event, an end event and no unreachable or unfinished step. The **Flow check** button in the page toolbar counts the errors (else the warnings) and, with **Check workflow**, lists the problems at any time; choosing a problem opens its step. The button is offered only while the content can change (Draft, Under review, Archived or a revision), so an Approved workflow and a kept version show none. A refused submission or approval opens the list. Editing is never refused.
- **Content needed to approve**, in the **Approval** card of **Workflow settings** (open it by its heading; it is closed until opened), decides whether a workflow with no steps is a warning (**Not required**) or an error (**Steps required**).
- An Approved workflow that a later rule refuses (a called workflow withdrawn since, for example) stays Approved and is marked **No longer valid**. The mark opens the list of problems, whose rows open the step; start a revision to correct them.
- A workflow that is Under review can still be changed and stays Under review, so it is approved as it then stands. An approval made from a page opened before the change is refused until the page is reloaded.
- **Changes during review**, in the **Review** card of **Workflow settings**, can guard this. With the guard, a changed workflow shows **Changed since submission**, and where a separate approver is required, nobody who changed it during the review may approve it. The copy made at submission is in the version list. A project with no choice of its own follows its parent project, then the organisation, which may stop projects choosing; the guard is off until chosen. On the project's page each open card names where its value comes from (**Set on this project**, **Inherited from parent project**, **Inherited from organisation** or **Module default**), and **Use inherited value** returns a project's own choice to the inherited one. Where the organisation has stopped projects choosing, the value is shown as text with the reason.
- An imported workflow always arrives as Draft.
- **Publish to organisation** copies a project's workflow into an organisation workflow, which arrives as Draft, so the organisation's flow check and approval apply to it. Where a separate approver is required, the person who published it may not approve it.
- A step can call another workflow. A called workflow cannot be withdrawn or deleted until the calls are removed.
- While an Approved workflow is revised, the approved version stays in use for callers and reports; the draft and the kept versions are chosen with the **Version N** pill. A project viewing an organisation workflow sees the approved version.
- The **Version N** pill lists a copy kept for each move and each **Save version**. **Restore version as draft** returns the content to a copy as a draft.

## Permissions

| Action | Permission |
|---|---|
| See a project's lifecycles | Any project member |
| Change a project's choice, including who may approve | **Manage project lifecycles** (project administrators and managers, organisation administrators) |
| Require a state or a separate approver, add an exemption | **Manage organisation lifecycles** (organisation administrators) |

Every change is recorded in the project's history (record type and state names only).

## Moving a record

A move the project does not allow is refused with the states that are allowed. The same rule applies to the application, the API and the MCP server.
