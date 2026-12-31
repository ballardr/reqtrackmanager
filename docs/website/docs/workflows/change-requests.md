---
sidebar_position: 5
---

# Change requests

## Proposing a change

Once a requirement is locked, go to the project's **Change Requests** page (the requirement's own **Requirement actions** menu also has a **Make change request** item):

1. Choose **new requirement** or **modify requirement**. For "modify requirement," pick the requirement first, then tick a checkbox for each field you actually want to change — only ticked fields become editable, pre-filled from the current value, and only ticked fields are proposed. Anything left unticked stays untouched when the change request is approved.
2. Optionally add **proposed links** — the "Add a link" dialog in the form — to trace the requirement to other records. They are created only if the approver merges them.
3. Give a **reason** for the change — required either way.
4. **Submit** it. This notifies the project's managers and stakeholders.

By default only stakeholders, administrators, and managers can submit change requests; a project setting (**Project Admin → Settings**) can open this up to ordinary members too.

## Deciding a change request

A project manager or administrator opens the change request and approves it (promotes it to **Approved**) or chooses **Reject** in the actions menu, with an optional decision note:

- **Approving** applies only the ticked fields to the target requirement (creating it, for a "new requirement" change request) and notifies the requester. A proposed attachment is only actually attached to the requirement once approved.
- **Reject** leaves the requirement untouched.
- If the change request proposes links, approving opens a dialog where every link that can still be created is ticked; untick any or all, then **Approve and merge N links** (or **Approve without links**). A link that can no longer be merged is shown disabled with the reason. See [Core Features → Change requests](../core-features/change-requests.md#proposing-links).

| Change request detail |
| --- |
| Tasks, advisory stakeholder votes, discussion, and approve/reject |
| ![Change request detail page with proposed links, tasks, stakeholder votes, and discussion](../../static/img/screenshots/change-request-detail.png) |

Someone who submitted a change request is never offered the Approved step or Reject on their own submission, even if they otherwise hold a role that could decide other change requests — separation of duties between proposing and approving a change is enforced by the server, not just hidden in the UI.

## Tasks and stakeholder votes

While a change request is open, anyone with access can:

- Add a **task** — a short description, an optional assignee and due date, and a done/not-done checkbox — for tracking follow-up work the change implies.
- Cast an **advisory stakeholder vote** (approve/reject, with an optional comment). This is a visible signal for whoever decides the change request; it never itself approves or rejects it. **View comments** next to the vote tally shows every comment left with a vote.

## Abandoning a change request

The creator — or a manager, on their behalf — can abandon a change request any time before it's decided, with **Abandon** and a reason. An abandoned change request has the status **Abandoned**, and **Restart** returns it to Draft.

## Where this fits

See [Change requests and baselines](../concepts/change-requests-and-baselines.md) for why the review workflow and separation of duties exist, [Core Features → Change requests](../core-features/change-requests.md) for the full field-by-field mechanics, and [Authoring and reviewing requirements](./authoring-and-reviewing-requirements.md) for what triggers the need for one in the first place.
