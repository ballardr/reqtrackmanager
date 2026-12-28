---
sidebar_position: 6
---

# Notifications and email

## In-app notifications

The bell icon in the top bar shows recent notifications — project joins, stage transitions, change-request activity, password changes, permission grants, and more — with an unread-count badge. Clicking a notification marks it read and, for anything about a specific requirement, change request, or project, jumps straight to it; **Mark all read** clears every unread one without navigating anywhere. Every surface (the bell, the Notifications page, the email and the daily digest) opens the notification at one address, which marks it read and goes to the page it concerns; see [Workflows → Notifications](../workflows/notifications.md#what-a-notification-opens) for what each type opens. The full notification history — searchable, not limited to the dropdown's recent slice — lives on the **Notifications** page in the nav's Global section.

A notification that names a record (a change request, a risk review, a requirement review, expiring evidence) carries its [qualified code](../reference/glossary.md#qualified-code), for example `ACME-CR-003 Wider doors`, because the list shows no project beside it.

### Membership changes made from outside the project

If an organisation admin (or anyone holding the org-level **grant roles** permission) adds or removes a project member without being a project manager or administrator of that project, the project's managers and administrators — including inherited ones — get a **Project members changed** notification. It covers direct member grants, by-email invites, organisation-group or project-group role grants, and project-group edits (adding or removing members, deleting a group). Changes made by the project's own managers, and changes to who is *inside* an organisation group, do not notify. Several changes by the same person within ten minutes are merged into one unread notification, so adding a whole team does not flood anyone. Like any type, it can be switched off per person under **Preferences**.

### Approvals and comments on any record

Every kind of record, in every module, tells the right people without any set-up:

- **A record awaits approval.** When a record moves to the step before approval (for example a Decision, Strategy, Guiding Principle or Workflow that goes to review), everyone who may approve it and may open it gets **Approval requested**. If a project turned the review step off, the request is sent when the record reaches the step before approval instead. The person who made the move is not told, and neither is the creator when [approval separation](./lifecycles.md) bars them from approving their own record.
- **A record is approved or refused.** Its creator and owners (a group owner reaches every member) get **Approved** or **Rejected**, except the person who decided.
- **A comment is added.** The record's owners and everyone subscribed to it are told, once; a person is subscribed to a record by commenting on it for the first time (see [Watching a record](#watching-a-record)).

Only a person who may already open the record is told, so a notification never discloses a record. A record owned by the organisation (an organisation-level Strategy) notifies members of that organisation and opens at its organisation page. Change requests, compliance assessments and traceability exceptions keep their own notices to their own approvers. The same three types appear under **Preferences → Notification preferences**, so each person can switch them off.

## Watching a record

Every record has a *Watching* tab beside Links and Activity. Choose **Subscribe** on it to be told of the record's new comments, and **Unsubscribe** to stop. Your first comment on a record subscribes you, so you hear the replies; a later comment of yours never subscribes you again, so unsubscribing holds. The tab's label shows the number of watchers. On a requirement or change request the same action is in the record's actions menu.

A project manager or administrator can also add a **user** or a **group** with the **+** button: a user is told of every new comment, and everyone in a group who can view the project is told too, with a change to the group's membership taking effect straight away. A user must be able to view the project; a group member without access is never notified, and deleting a group removes its watching. Losing access to a project removes your subscriptions to its records.

A record that the organisation owns (an organisation-level Strategy, Persona or Stakeholder) has the same tab on its organisation page. Any member of the organisation can subscribe, and an organisation administrator adds and removes other users and groups of the organisation.

## Per-type preferences and digests

**Preferences → Notification preferences** lets each person choose, per notification type, whether they want it in-app, by email, or both, and whether email notifications arrive instantly or batched into a daily digest — so nobody has to choose between "know everything immediately" and "silence."

| Notification preferences |
| --- |
| Per-type in-app/email toggles and instant-vs-digest delivery |
| ![Notification preferences page with per-type in-app and email toggles](../../static/img/screenshots/notification-preferences.png) |

## Outgoing email

Outgoing email is a branded, self-contained HTML template — light/dark theme aware, with a plain-text fallback and an embedded (not externally hosted) logo — that resolves an organisation's own branding, falling back to the platform default. Every email includes a one-click, no-login **unsubscribe** link that updates the same preference the logged-in Preferences page controls, logged to the audit trail either way.

```mermaid
flowchart LR
    Event[Notifiable event occurs] --> Pref{Preference for this type?}
    Pref -->|In-app| Bell["Bell dropdown + Notifications page"]
    Pref -->|"Email, instant"| Send["Send branded email<br/>once the change is saved"]
    Pref -->|"Email, digest"| Queue[Queue for daily digest]
    Queue --> Digest[Daily digest email]
    Send --> Unsub["Unsubscribe link (no login required)"]
    Digest --> Unsub
    Unsub --> Audit["Preference updated + audit log entry"]
```

The daily digest lists your notifications of the last seven days that you have not read and that were not in an earlier digest. A notification you read before the digest is sent is left out, and nothing is sent when none remain.

An instant email is sent in the background after the change that caused it has been saved, so a slow or unreachable mail server never delays the person who made the change, and no email describes a change that was not saved. If the mail server refuses a message, the notification stays in the application and the failure is written to the server log.

## Where this fits

See [Discussions, notifications, and audit](../concepts/discussions-notifications-and-audit.md) for the underlying model, and [Workflows → Notifications](../workflows/notifications.md) for the end-to-end task walkthrough.
