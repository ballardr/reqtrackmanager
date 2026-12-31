---
sidebar_position: 4
---

# Requirement actions

A requirement action is a required task — a review, a test, or any other project-defined activity — needed to satisfy one or more requirements. It's distinct from a requirement's own review-date/outcome fields (a single recorded outcome tied to one requirement's scheduled review): an action has its own first-class, project-scoped identity, its own `ACT-NNN` code, and its own discussion thread and file attachments, so a single action — one test run, one audit — can be linked from several requirements at once instead of belonging to exactly one.

| Action detail |
| --- |
| An action's results, assignee, due date and discussion, with its linked requirements in the Links panel |
| ![Action detail page showing results, assignee, and discussion, with a Links panel listing two linked requirements](../../static/img/screenshots/action-detail.png) |

## Creating and linking actions

Go to a project's **Actions** page and click **New action**. Give it a title, pick an **action type** (project-defined, e.g. "Review" or "Test" — configured in **Project Admin → Fields & actions**), and optionally an assignee (a user, an organisation group or one of the project's groups) and due date. Link it to a requirement it helps satisfy from that requirement's Actions section — unlinking removes that association without deleting the action itself, since it may still be linked elsewhere. The action's own page lists its linked requirements in the [Links panel](links-and-traceability.md#the-links-panel), where it can also be linked to other kinds of record.

The **Actions** list and the action's page show a group assignee with its icon and name; hover to see its kind and member count. Deleting a group that still has actions assigned asks you to hand them to someone else or leave them unassigned.

## Results

An action has no outcome state of its own. Its **Results** card on the detail page lists each requirement the action serves with a **Result**, **Passed**, **Failed** or **Not recorded**, and a note, stamping who recorded it and when. Choosing **Not recorded** clears the result and its note. An action that serves no requirement records one result of its own. A result for one requirement never changes another's, so one test run can pass one requirement and fail another. Unlike a requirement, an action has no versioned content of its own and does not go through draft, review or approval; it is Active until it is withdrawn.

## Filtering and withdrawing

The Actions list filters by type and result (**Not recorded**, **All passed** or **Has a failed result**), and **Include ended** brings back actions that have been withdrawn rather than deleted — actions, like requirements, are never hard-deleted, only withdrawn with a reason, so the record of what was done is preserved.

## Where this fits

See [Requirements management](./requirements-management.md) for how a requirement itself is authored and reviewed, and [Workflows → Requirement actions](../workflows/requirement-actions.md) for the end-to-end task walkthrough.
