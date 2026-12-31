---
sidebar_position: 15
---

# Strategy

A **Strategy** records a specific objective and the plan for reaching it — current state, desired future state, rationale, expected outcomes, constraints, and how success will be measured. A Strategy has a **type**: the default types are **Strategy** and **Future state** (the vision a Strategy aims at, with a target date and assumptions), and an organisation can add its own (see [Strategy types](#strategy-types)). An organisation records its own Strategy (e.g. "lead the market in autonomous aerial inspection"); a project can record a narrower Strategy that implements a slice of it (e.g. "win the populated-corridor inspection contract") — see [Overview → The chain](./overview.md#the-organisation-strategy--project-strategy--requirements--implementation-chain) for how the two connect.

| A project Strategy in Active status |
| --- |
| Falcon-3's Strategy record: its fields and version history, with its Defines, Is driven by and Drives links in the Links panel |
| ![Detail view of an Active Strategy for the Falcon-3 project, showing its fields and a Links panel with a Defines link to a Strategy of type Future state, an Is driven by link to a Pain Point and a Drives link to a Requirement](../../../static/img/screenshots/strategy-detail.png) |

## Scope

Exactly one of `organization_id`/`project_id` is set on a Strategy — `scope` is `organization` or `project`.

## Fields

| Field | Holds |
| --- | --- |
| `unique_code` | The record code, numbered per type prefix: `STR-001` for a Strategy, `FUT-001` for a Future state. It is numbered within the organisation for a record the organisation owns and within the project for a project's own, never reused, and never changed when the type changes. Where it is shown outside its own project, an organisation-owned record reads `ACME-STR-001` (the organisation's code in front). |
| `type` | The Strategy type (see below). A new version can change it; the code stays. |
| `title` | Short display title. |
| `objective` | The Strategy's objective/strategic theme. Optional for every type. |
| `current_state` / `desired_future_state` | The state being moved from and to. |
| `target_date` | When the desired state is targeted to be reached, if known. |
| `assumptions` | Assumptions the Strategy relies on. |
| `rationale` | Why this Strategy exists. |
| `expected_outcomes` | What success looks like. |
| `constraints` | Known constraints. |
| `measures_of_success` | How success will be measured. |
| `priority` | `low` / `medium` / `high`. |
| `time_horizon` | `short_term` / `medium_term` / `long_term`. |
| `status` | Lifecycle state, below. |

## Strategy types

The type list is configured per organisation and is a vocabulary like the Pain point types: an organisation sets its types under **Organisation admin → Strategy types**, a project hides an organisation type or adds its own under **Project admin → Strategy types**, and a child project uses its nearest ancestor's list when it has none of its own. Each type can carry a **Code prefix** (letters and digits, for example `FUT`); a type without one numbers as `STR`. The default types are:

| Type | Code prefix | Use |
| --- | --- | --- |
| Strategy | none (`STR`) | An objective and the plan for it. |
| Future state | `FUT` | The vision a Strategy is aiming at. |

| A Strategy of type Future state |
| --- |
| Falcon-3's Future state: current and desired state, outcomes, success measures, and its "Is defined by" link back to the Strategy that defines it |
| ![Detail view of an Active Strategy of type Future state for the Falcon-3 project, showing its current and desired state, outcomes, success measures, assumptions, and a Links panel with an "Is defined by" link to the Strategy that defines it](../../../static/img/screenshots/future-state-detail.png) |

Changing the type of a record is a new version: the record keeps its code, and the type shown in the version history is the type at that version. A type used by a record cannot be deleted; a project hides it instead. Type-specific approval policy applies per type name.

## Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> UnderReview: submit for review
    UnderReview --> Draft: send back (comment required)
    UnderReview --> Active: approve
    Draft --> Abandoned: abandon (a reason)
    UnderReview --> Abandoned: abandon (a reason)
    Active --> Withdrawn: withdraw (a reason; Superseded when a new Strategy that supersedes this one is itself Active)
    Withdrawn --> Active: reinstate
    Withdrawn --> Draft: restart (a new draft copy)
    Abandoned --> Draft: restart
```

There is no `Rejected` status; a Strategy sent back for rework from `Under review` returns to `Draft` instead, with a mandatory comment. Approval is the move into **Active**, and a project can turn **Under review** off.

**Content lock:** every field above becomes read-only from **Active** onward — Active, Withdrawn and Abandoned all lock.

**Version history:** full — every edit closes the current version and opens a new one (`StrategyVersion`).

## Roles

| Role | Scope | Grants |
| --- | --- | --- |
| **Strategy Owner** | Project | Creates, manages and links a project's Strategy records. |
| **Strategy Approver** | Project | Approves, supersedes, and withdraws a project's Strategy records. |
| **Organisation Strategy Owner** | Organisation | The organisation-scoped equivalent of Strategy Owner. |
| **Organisation Strategy Approver** | Organisation | The organisation-scoped equivalent of Strategy Approver. |

Both compose with roles that already carry equivalent authority elsewhere — an org admin, or (for the project-scoped pair) that project's own Project Manager.

## Relationships

| Relationship | Target | Reverse label |
| --- | --- | --- |
| Drives | Requirement | Is driven by |
| Requires resolution of | Open Question | Resolution is required by |
| Contributes to | Strategy (another one) | Is contributed to by |
| Defines | Strategy (another one, for example of type Future state) | Is defined by |

`Contributes to` is the mechanism for a project Strategy to reference the organisation Strategy (or another Strategy) it implements a slice of. A Strategy is also the target of two relationships built from the other side: [Pain Point](./pain-point.md)'s **Drives** (shown here as "Is driven by") and [Guiding Principle](./guiding-principle.md)'s **Supports** (shown here as "Is supported by"). See [Relationships → Cross-artefact relationships](./relationships-and-types.md#cross-artefact-relationships) for the full picture across all four artefact types.

Adding a link needs the **Link** or **Manage** permission on the record, which a Project Manager and a Strategy Owner hold and an organisation can give to others with the [Link editor role](../../core-features/role-management.md#the-link-editor-role). Supersession, below, needs the **Strategy Owner** role (or its organisation-scoped equivalent).

A [Decision](../decision-management-module/overview.md) can **support** a Strategy. See [Relationships → Links to Decisions](./relationships-and-types.md#links-to-decisions).

## Supersession

A Strategy supports **Supersedes** / **Is superseded by**, the same mechanism Decision Management's own Decisions use: creating the link and having the new Strategy itself reach Active is what withdraws the old one with the reason Superseded.

## Where this fits

See [Overview](./overview.md) for the artefact-type summary and enabling the module, .
