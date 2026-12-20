---
sidebar_position: 17
---

# Pain Point

A **Pain Point** records a problem, deficiency, or improvement opportunity motivating a [Strategy](./strategy.md) or Requirement — with a source, its impact, supporting evidence, and a configurable type. Unlike Strategy, Future State, and Guiding Principle, a Pain Point is **project-scoped only** — there is no organisation-scoped equivalent. By default **Pain Point Managers** submit them, and ordinary requests are raised as [Enhancement Requests](../product-feedback-module/enhancement-request.md) instead. A project or organisation can [allow any project member to submit](#who-can-submit), which is the broad creation model: any member raises a Pain Point and attaches evidence files. The **Pain Point Manager** role is always needed to triage, decide, reclassify, or manage the type vocabulary (see [Roles](#roles) below).

| A project's Pain Points |
| --- |
| Falcon-3's Pain Points with their scores, filterable by status — including Addressed, Rejected, Duplicate, Blocker and Intentional examples (clear **Open only** to see the closed ones). The Blocker and Intentional badges follow the title |
| ![Pain Points list for the Falcon-3 project showing seven Pain Points with status and score columns, a Blocker badge, and an Intentional badge](../../../static/img/screenshots/pain-point-list.png) |

| An Addressed Pain Point with its persona scores |
| --- |
| Falcon-3's "field inspectors re-key paper reports" Pain Point — description, source, impact, evidence, and the Scoring section (relationships, including the Duplicate-of link from another Pain Point, sit below it) |
| ![Detail view of an Addressed Pain Point for the Falcon-3 project, showing its description, source, impact, evidence, and a Scoring section with a model selector and a persona score](../../../static/img/screenshots/pain-point-detail.png) |

The list opens on **open** Pain Points only (Submitted, Triaged and Accepted): **Open only** is ticked, and clearing it adds the Rejected, Addressed, Completed and Withdrawn ones. A link that names a status, such as the Accepted figure in a report, opens the list with that status and **Open only** off.

## Fields

| Field | Holds |
| --- | --- |
| `unique_code` | The record code, `PP-001`: numbered per project and never reused. |
| `pain_point_type_id` | An effective type for this project — see [Pain Point type vocabulary](#pain-point-type-vocabulary) below. |
| `title` | Short display title. |
| `description` | Description of the problem. |
| `source` | Where this Pain Point came from. |
| `impact` | Its impact. |
| `evidence` | Supporting evidence (in addition to any file attachments). |
| `priority` | `low` / `medium` / `high`. |
| `owner` | Who owns this Pain Point, if assigned: a user or a group (see [Groups as owners](./overview.md#groups-as-owners)). |
| `date_identified` | Defaults to today if omitted at creation. |
| `is_intentional` | Marks a **deliberate limitation** (for example, a restriction in a lower product tier that drives upgrades). It is still scored, but isn't something to fix, so the list can hide it. |
| `status` | Lifecycle state, below. |

## Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Submitted
    Submitted --> Triaged: triage
    Triaged --> Rejected: reject (comment required)
    Triaged --> Rejected: mark duplicate (comment required; the original is the successor)
    Triaged --> Accepted: accept
    Accepted --> Addressed: address
    Addressed --> Completed: complete
    Accepted --> Withdrawn: withdraw (a reason)
    Addressed --> Withdrawn: withdraw (a reason)
    Withdrawn --> Accepted: reinstate
    Completed --> Addressed: reopen
    Rejected --> Submitted: restart
```

A project may turn **Triaged** off: a Pain Point then goes from Submitted straight to Accepted, and Reject and Mark duplicate are available at Submitted. See [Lifecycles](../../core-features/lifecycles.md).

A genuinely **branching** lifecycle, unlike Strategy/Future State/Guiding Principle's linear-chain-plus-terminal-branch shape — `Triaged` has three legal next states, not one.

**Content lock:** only the three terminal states lock — **Rejected**, **Withdrawn** and **Completed**. `Accepted` and `Addressed` stay unlocked, deliberately, since a Pain Point Manager may still need to reassign its owner or adjust its priority while work is genuinely in progress.

**Version history:** none — a Pain Point is mutated in place, with every change and transition recorded via the audit log rather than a version table.

## Roles

| Role | Scope | Grants |
| --- | --- | --- |
| **Pain Point Manager** | Project | Triages, classifies, and decides Pain Points (reject/accept/address/close), and manages the project's own Pain Point type overrides. A single elevated role, not an owner/approver pair — this artefact names one "Pain Point Manager / Project Manager" tier rather than a two-tier split. |
| **Pain Point Type Admin** | Organisation | Manages the organisation's shared Pain Point type vocabulary and its [scoring configuration](./pain-point-scoring.md#configuring-scoring). |

## Who can submit

By default only **Pain Point Managers** (project managers hold this tier too) can submit a Pain Point. A project administrator, or an organisation administrator for the whole organisation, can allow any project member to submit. Editing, triage and scoring are for Pain Point Managers whichever is chosen, and members can still comment and attach evidence. Organisations that existed before this setting was introduced were set to allow any project member, so their members keep submitting until an administrator changes it.

| Where | Who sets it | Choices |
| --- | --- | --- |
| **Project Admin → Pain Points → Pain point submission** | Project administrator | Inherit, Any project member, Pain Point Managers only |
| **Organisation Admin → Pain Points → Pain point submission** | Organisation administrator | Not set (Pain Point Managers only), Any project member, Pain Point Managers only |

A project follows its own setting; otherwise its parent project's, then the organisation default, then Pain Point Managers only. The project panel shows which of these applies. Where submission is restricted to managers, a member sees the reason in place of **New Pain Point**, with a pointer to Enhancement Requests when Product Feedback is enabled; the same rule applies to list import, the Links panel and the MCP `create_pain_point` tool. The setting travels in project and organisation exports.

## Relationships

| Relationship | Target | Reverse label |
| --- | --- | --- |
| Drives | Strategy | Is driven by |
| Motivates | Requirement | Is motivated by |
| Raises | Open Question | Is raised by |
| Related to *(untyped)* | Future State | — |
| Duplicate of | Pain Point (another one) | Is duplicated by |

A Pain Point has no supersession concept (unlike Strategy/Future State/Guiding Principle) — a Pain Point believed obsolete is instead recorded with the **Duplicate of** relationship above, as the screenshot at the top of this page shows. Creating a relationship from a Pain Point requires the **Pain Point Manager** role. See [Relationships → Cross-artefact relationships](./relationships-and-types.md#cross-artefact-relationships) for the full picture across all five artefact types.

`Pain Point → Addresses → Decision` is reserved but not yet built — see [Relationships → Reserved relationship types](./relationships-and-types.md#reserved-relationship-types-not-yet-available).

## Pain Point type vocabulary

A Pain Point's `type` comes from a **two-tier, configurable** vocabulary rather than a fixed enum:

```mermaid
flowchart TD
    Org["Organisation"] --> OrgType["PainPointTypeDefinition<br/>(org-scoped shared base)"]
    Project["Project"] --> ProjType["ProjectPainPointType<br/>(local override or fully local type)"]
    OrgType -.overridden by.-> ProjType
    ProjType --> Effective["Effective type list<br/>(what a project's Pain Point form offers)"]
    OrgType -->|not overridden| Effective
```

- **Organisation-scoped base types** (`PainPointTypeDefinition`) — the shared vocabulary every project in the organisation starts from, managed by the **Pain Point Type Admin** role. Every organisation is seeded with three defaults when the module is enabled: **Market**, **User**, and **Operator**.
- **Project-scoped overrides/local types** (`ProjectPainPointType`) — a project can override an org type's name or enabled-state just for itself, hide it (the delete button on an organisation type hides it in this project; **Add organisation defaults** shows it again), or define a fully project-local type with no org type behind it at all. Pain Points that already use a hidden type keep it. Managed by the **Pain Point Manager** role, from that project's own admin page.
- **Definition** — each type can carry an optional explanation of what belongs under it ("A problem for the people who run or maintain the product"). It shows under the **Type** field when someone raises a Pain Point, so the right type is a quick choice. An organisation sets it in the Pain point types panel; a project can write its own text for an organisation type (it replaces the organisation's in that project only) or clear it to show the organisation's again. A project-only type has just its own.
- A project's *effective* type list is its own rows layered over the organisation's base types — an org type a project hasn't touched appears as-is; one it has overridden shows the project's own name/enabled-state/definition instead.

| Managing an organisation's Pain point types |
| --- |
| The org-scoped Pain point types panel, from Organisation Management |
| ![Organisation Pain point types panel showing Market, User, and Operator types with reorder and disable controls](../../../static/img/screenshots/pain-point-types-org.png) |

Guiding Principle, by contrast, has no type field or configurable vocabulary at all — see [Known limitations](./known-limitations.md).

## Scoring

Pain Points are prioritised per persona on Severity, Frequency and Confidence rather than a single Low/Medium/High priority, and the **Score** column ranks the list. See [Pain point scoring](./pain-point-scoring.md) for the levels, models, roll-ups, the Blocker badge, intentional limitations, and how to configure them.

## Where this fits

See [Overview](./overview.md) for the artefact-type summary, and [Relationships and types](./relationships-and-types.md) for the full cross-artefact relationship picture.
