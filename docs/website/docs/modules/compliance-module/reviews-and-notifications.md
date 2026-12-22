---
sidebar_position: 4
---

# Scheduled reviews and notifications

Assessing a project once isn't the end of the story — a standard's own requirements, or a project's assignment to one, need periodic revisiting, and people need to actually find out when that's due rather than having to check every day. This page covers both halves of that: scheduled reviews, and the background notifications built on top of them.

## Scheduled reviews

The review reminders are sent by the same daily sweep as the reminders of other record types. A project's Governance review policy can set the reminder lead and a default owner for its project reviews; a default owner is told in addition to the Compliance Officers when a review has no owner. A review of a standard belongs to the organisation, so no project policy applies to it.

A standard itself, or a project's assignment to one, can have one or more scheduled reviews, each carrying:

- A **frequency label** (e.g. quarterly, annually) describing the intended cadence.
- An optional **automatic recurrence** — if set, completing a review automatically schedules the next one.
- A **next-due date**.
- An **owner** — who's responsible for actually carrying it out: a user, or a group (see [Groups as owners and assignees](./overview.md#groups-as-owners-and-assignees)). A recurring review's next cycle keeps the same owner.
- Once completed, a retained **outcome**.

A standard's own reviews are on its **Reviews** section (left navigation of the standard); an assignment's reviews are on the **Reviews** tab of the assignment. Both lists work the same way: **Schedule review** adds one, the title of a row opens its detail, and the row's menu offers **Edit**, **Complete** and **Delete** while the review is scheduled (a completed review is retained history). The detail of an assignment's review also lists the project's **evidence** linked to it; link evidence from the picker and unlink it with **Unlink**. A standard's own review has no evidence, because evidence belongs to a project.

Completing a recurring review creates the next cycle as a new row rather than reopening the old one, so review history is never overwritten. For example, a quarterly review of "Customer Security Addendum" completed on the 15th of the month, with its outcome recorded, immediately produces a new row due roughly three months out — the completed review stays exactly as it was recorded, and a later audit can see the full sequence of past outcomes rather than just the most recent one.

## Notification triggers

Daily background sweeps notify the relevant Compliance Officers/Managers about the following conditions. Each notification is sent at most once per underlying event, not repeated on every sweep — an evidence item that's already triggered its "expiring soon" notification won't send it again the next day just because the sweep ran again.

| Trigger | Who's notified | Fires when |
| --- | --- | --- |
| Evidence approaching or past expiry | Compliance Officers/Managers with access to the project | The evidence's own expiry date enters its "expiring soon" window, or passes |
| Required action approaching or past its due date | The action's assignee (every member, when it is a group), or Compliance Officers/Managers when it has none | The action's due date enters its "approaching" window, or passes |
| Scheduled review coming due or overdue | The review's owner (every member, when it is a group), plus Compliance Officers/Managers | The review's next-due date enters its "coming due" window (14 days, or the lead the project's Governance review policy sets), or passes |
| Project's target compliance date approaching or passed | Compliance Officers/Managers with access to the project | The project's own target date (where set) enters its "approaching" window, or passes |
| A requirement assessed Non-Compliant | Compliance Officers/Managers with access to the project | The compliance status changes to Non-Compliant |
| An approval request, or an approval invalidated by a material change | The relevant approver, or Compliance Officers/Managers | A requirement is submitted for approval, or a previously Approved/Pending requirement is flagged Requires Re-assessment (see [Approval/sign-off](./assessing-a-project.md#the-five-things-an-assessment-tracks)) |

## Where this fits

See [Assessing a project](./assessing-a-project.md) for the assessment states these notifications are reacting to, and [Overview → Roles](./overview.md#roles) for who "Compliance Officers/Managers" resolves to on a given project.
