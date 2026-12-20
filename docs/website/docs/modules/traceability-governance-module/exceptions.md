---
sidebar_position: 59
---

# Traceability exceptions

An **exception** is an approved departure of one record from one rule: the record cannot have the link, and someone with the authority accepts that, with a reason. It has a code (`TEX-001`), and it never makes a rule read as met. Everywhere a status is shown, **Excepted** is separate from **Complete**.

## Requesting

Request one from the **Exceptions** card on the record (**New exception**), or from the **Exceptions** tab of the project's **Traceability** page. Anyone who may view the record's type can request; requesting grants nothing.

| Field | Meaning |
| --- | --- |
| **Reason** (required) | Why the record cannot meet the rule. The approver decides on this. |
| **Title** | Empty for a title naming the rule. |
| **Requester** | A user or group. Defaults to the person raising it. |
| **Nominated approver** | A user or group who is told of the request and may record reviews. Nomination gives no right to approve. |
| **Expiry date** | The last day the exception covers. Without a date it covers until revoked. |
| **Review date** | When it is next to be reviewed. The requester is reminded when it is due and overdue; it does not end the cover. A [review policy](./review-policies.md) interval limits how far ahead it can be set. |

Evidence files and comments can be added to the exception. An exception takes no links: its record and rule are its own fields.

| The Exceptions tab of the Traceability page |
| --- |
| Each exception with its record, rule, status, cover and dates |
| ![The Exceptions tab of the Traceability page of the Falcon-3 Inspection Drone project with one covering exception and one requested](../../../static/img/screenshots/traceability-exceptions.png) |

## Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Requested
    Requested --> Approved: Approve
    Requested --> Rejected: Reject (comment)
    Requested --> Cancelled: Withdraw the request
    Approved --> Withdrawn: Revoke (the reason Revoked, with a note)
    Rejected --> Requested: Request again
    Cancelled --> Requested: Request again
    Withdrawn --> Requested: Request again
```

An approved exception is locked: only the nominated approver and the review date can change, its evidence cannot be removed, and it cannot be archived while it covers. To change anything else, revoke it and request it again.

| An approved exception |
| --- |
| The record, the rule, whether it covers, the reason and the people and dates |
| ![The page of an approved traceability exception showing its record, rule, cover, reason, requester, expiry date and review date](../../../static/img/screenshots/traceability-exception.png) |

## Who may approve

| Rule | Who may approve or reject |
| --- | --- |
| A project's rule, or a Default or Opt-in profile's | Organisation administrators and project managers (**Approve traceability exceptions**), holders of the **Approve-Baseline** permission on exceptions, and roles an [approval policy](./lifecycle-and-approval-policies.md#approval-policy) names |
| A rule of an **Enforced** profile | Only someone who holds the right for the whole organisation (**Approve traceability exceptions** or **Manage organisation traceability**). A project cannot waive what its organisation enforces |

**A requester does not approve their own exception**, with one case: an organisation administrator may, with a required comment, and the exception is marked **Self-approved**. The organisation or the project can require a separate approver even of an administrator ([who may approve](../../core-features/lifecycles.md#who-may-approve-the-creator-or-another-person)). "Requester" covers the person who raised it, the named requester and every member of a requester group.

No AI assistant tool approves an exception.

## When it covers

An exception covers while all of these hold; otherwise its **Cover** says why not.

| Cover | Meaning |
| --- | --- |
| **Covering** | Approved and in force. |
| **Not approved** | Requested, rejected, cancelled or withdrawn (revoked). |
| **Expired** | The expiry date has passed, on the viewer's own calendar. |
| **Rule no longer applies** | The rule was deleted, hidden or switched off. |
| **Needs organisation approval** | The organisation enforces the rule and the approval was not given at that level. |

If a rule's requirement or conditions are edited after approval, the exception keeps covering and is marked **Rule changed since approval**, so that someone can review it. A change to the rule's name, description or level does not mark it.

## Finding them

The **Exceptions** tab shows each exception's record, rule, status, cover, expiry date and requester, with **Open only** for those awaiting a decision or in force. Exceptions are searchable, exportable and importable like other records; an import creates requests and never approves them. Governance health reports how many of the requested and approved exceptions are in force.
