---
sidebar_position: 18
---

# Guiding Principle

A **Guiding Principle** records a standing statement of value or constraint a later decision should be checked against — e.g. "prefer proven hardware over novel hardware for flight-critical systems." It's kept versioned specifically so the reasoning behind a decision that cited a principle stays resolvable even after that principle is superseded.

| A Guiding Principle in Active status |
| --- |
| Falcon-3's "field reports are captured once" Guiding Principle — statement, rationale and owner, with the Links panel beside it |
| ![Detail view of an Active Guiding Principle for the Falcon-3 project, showing its principle statement, rationale, an assigned owner, and the Links panel](../../../static/img/screenshots/guiding-principle-detail.png) |

## Scope

Exactly one of `organization_id`/`project_id` is set — `scope` is `organization` or `project`, the same discriminator Strategy use.

## Fields

| Field | Holds |
| --- | --- |
| `unique_code` | The record code, `GP-001`: numbered within the organisation for one the organisation owns and within the project for a project's own, and never reused. Where it is shown outside its own project, an organisation-owned Guiding Principle reads `ACME-GP-001` (the organisation's code in front). |
| `name` | Short display name. |
| `principle_statement` | The principle itself. |
| `rationale` | Why this principle exists. |
| `priority` | `low` / `medium` / `high`. |
| `owner` | Who owns this principle, if assigned: a user or a group (see [Groups as owners](./overview.md#groups-as-owners)). |
| `status` | Lifecycle state, below. |

Unlike Pain Point, a Guiding Principle has no `type` field or configurable type vocabulary at all.

## Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> UnderReview: submit for review
    UnderReview --> Draft: send back (comment required)
    UnderReview --> Active: approve
    Draft --> Abandoned: abandon (a reason)
    UnderReview --> Abandoned: abandon (a reason)
    Active --> Withdrawn: withdraw (a reason; Superseded when a new Guiding Principle that supersedes this one is itself Active)
    Withdrawn --> Active: reinstate
    Withdrawn --> Draft: restart (a new draft copy)
    Abandoned --> Draft: restart
```

Approving a Guiding Principle moves it from **Under review** to **Active** and takes the approval gate. A project can turn **Under review** off, so a Draft goes straight to Active through the same approval. **Withdrawn** (with a reason such as Superseded or Retired) is kept as its own state for exactly the version-history reason in this page's own intro above.

**Content lock:** from **Active** onward — Active, Withdrawn and Abandoned all lock, the same rule as Strategy.

**Version history:** full (`GuidingPrincipleVersion`) — see this page's own intro for why this one matters more here than it might first appear.

## Roles

| Role | Scope | Grants |
| --- | --- | --- |
| **Guiding Principle Owner** | Project | Creates, manages and links a project's Guiding Principle records. |
| **Guiding Principle Approver** | Project | Approves, supersedes, and withdraws a project's Guiding Principle records. |
| **Organisation Guiding Principle Owner** | Organisation | The organisation-scoped equivalent of Guiding Principle Owner. |
| **Organisation Guiding Principle Approver** | Organisation | The organisation-scoped equivalent of Guiding Principle Approver. |

## Relationships

| Relationship | Target | Reverse label |
| --- | --- | --- |
| Supports | Strategy | Is supported by |
| Informs | Requirement | Is informed by |

Adding a link needs the **Link** or **Manage** permission on the record, which a Project Manager and a Guiding Principle Owner hold and an organisation can give to others with the [Link editor role](../../core-features/role-management.md#the-link-editor-role). Supersession, below, needs the **Guiding Principle Owner** role (or its organisation-scoped equivalent). See [Relationships → Cross-artefact relationships](./relationships-and-types.md#cross-artefact-relationships) for the full picture across all four artefact types.

A Guiding Principle can **guide** a [Decision](../decision-management-module/overview.md). See [Relationships → Links to Decisions](./relationships-and-types.md#links-to-decisions).

## Supersession

A Guiding Principle supports **Supersedes** / **Is superseded by**, the same mechanism a Strategy uses: creating the link and having the new Guiding Principle itself reach Active is what withdraws the old one with the reason Superseded.

## Where this fits

See [Overview](./overview.md) for the artefact-type summary, and [Known limitations](./known-limitations.md) for why this artefact has no type vocabulary the way Pain Point does.
