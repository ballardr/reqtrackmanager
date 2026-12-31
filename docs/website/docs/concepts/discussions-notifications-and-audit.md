---
sidebar_position: 6
---

# Discussions, notifications, and audit

## Discussion is not the change log

Every record, of any type, has two separate records of activity:

- **The change log** — the formal, versioned history described in [Requirements, versions, and the lifecycle](./requirements-versions-and-lifecycle.md): who changed what, and when, as part of the governed content itself.
- **The discussion thread** — informal comments (which can carry their own file attachments) for the conversation *around* the record: clarifying questions, context, back-and-forth that isn't itself part of the approved content.

```mermaid
flowchart TB
    Item["A record"] --> ChangeLog["Change log\n(formal, versioned, part of governed content)"]
    Item --> Discussion["Discussion thread\n(informal comments, can attach files)"]
    Item --> Audit["Audit trail\n(security & admin events)"]
```

One consequence of the split: a discussion comment can still be added to a *locked* requirement, since it was never part of that requirement's governed content in the first place.

## Notifications

In-app and email notifications tell people what changed without forcing them to poll the app for it — stage transitions, change request activity, comments and mentions, changes to a record they follow, roles granted and removed, and more. A person follows a record with **Subscribe** on its **Watching** tab. Each notification type can be configured per person as in-app, email, or both, and email delivery can be instant or batched into a daily digest, so nobody has to choose between "know everything immediately" and "get one email a day."

## Audit

Security- and administration-relevant events — logins, permission grants, password changes — are recorded to an audit trail independent of any one requirement's own change log, giving a project or organisation a record of *who did what* across the system, not just *what changed on this item*. A configuration change to a control records the values before and after, and organisation administrators and auditors read the organisation's events in the [organisation audit log](../workflows/administering-an-organisation.md#audit-log).

## Why the separation

Collapsing discussion, formal change history, and security audit into one feed would make each of them worse at its own job: a change log cluttered with chit-chat is harder to audit, and a security audit trail mixed with informal comments is harder to search when it actually matters. See [Notifications and email](../core-features/notifications-and-email.md) for the day-to-day mechanics of discussion, notifications, and reporting on project history.
