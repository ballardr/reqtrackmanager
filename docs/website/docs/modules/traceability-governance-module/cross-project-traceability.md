---
sidebar_position: 61
---

# Cross-project traceability

When projects are [nested](../../core-features/links-and-traceability.md#linking-across-nested-projects), a requirement of a subsystem can derive from a requirement of its programme. With the **Cross-project traceability** part on, traceability rules count those links. The part needs **Traceability rules**.

The links themselves are core: they are made, shown and removed whether or not the part is on, and switching it off never removes or blocks one.

## What counts

```mermaid
flowchart TD
    L["A link into another project"] --> P{"Part on for the project<br/>being judged?"}
    P -->|no| N["Not counted"]
    P -->|yes| C{"Are the two projects still<br/>parent and child of one chain?"}
    C -->|no| N
    C -->|yes| W{"A baseline or approval check,<br/>or the organisation counts for everyone?"}
    W -->|yes| Y["Counted"]
    W -->|no| V{"Can the viewer open that project<br/>and view the record type?"}
    V -->|yes| Y
    V -->|no| N
```

- Only a project and its parents or children count. Siblings are never linked.
- A rule's link requirement can be limited, under **Linked record is in**, to **This project**, **Parent project** or **Child project**; choosing none (*Any project*) sets no limit.
- A rule that can be met only by a link into another project is not evaluated while the part is off, and refuses nothing.

## Who sees what

Baseline and approval checks always count every such link, so a check has one answer whoever starts it. An organisation chooses what status screens count, under **Organisation Administration → Governance → Cross-project traceability**:

| Links counted on status screens | A person sees |
| --- | --- |
| **Projects the person can open** (default) | Only links into projects they have access to. A record can read as not meeting a rule for one person and meeting it for another, and a baseline can pass although their screen shows a gap. A notice says so when a link was left out, without saying how many or where. |
| **Every parent and child project** | The same result as everyone else. They learn that a qualifying link exists in a project they cannot open, never which record it reaches. |

No status, count or refusal names a record in a project the person cannot open.

| The organisation's counting setting |
| --- |
| Which links into parent and child projects status screens count |
| ![The Cross-project traceability page of Organisation Administration with the Links counted on status screens setting](../../../static/img/screenshots/traceability-cross-project.png) |

## Seeing several projects at once

The record status view and a rule's results can be widened to a project's sub-projects with the project filter. A project is included only if you can open it, its traceability rules are on and you may view the record type there. Each project is judged by its own rules, and rows from other projects are labelled. A matrix can be widened the same way. Coverage cannot: rules and matrices belong to each project, so a summed figure would mix definitions.

## Permissions

Changing what status screens count needs **Manage organisation traceability**. A project cannot override it, because it decides what members learn about projects they cannot open. Making a link across projects needs a role on both: see [Links and traceability](../../core-features/links-and-traceability.md#linking-across-nested-projects).
