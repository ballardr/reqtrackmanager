---
sidebar_position: 20
---

# Relationships and types

Each of Context & Strategy's four artefact types has its own dedicated page — [Strategy](./strategy.md), [Pain Point](./pain-point.md), [Guiding Principle](./guiding-principle.md), [Open Question](./open-question.md) — with the shared [Links panel](../../core-features/links-and-traceability.md#the-links-panel) beside it, covering the links that artefact has. This page is the bird's-eye view across all four at once, with the links that a Decision makes to them.

## Cross-artefact relationships

```mermaid
flowchart LR
    PP["Pain Point"] -- Drives --> S["Strategy"]
    PP -- Motivates --> REQ["Requirement"]
    PP -- Raises --> OQ["Open Question"]
    PP -. Related to .-> FS["Strategy of type Future state"]
    PP -- Duplicate of --> PP

    S -- Drives --> REQ
    S -- Defines --> FS
    S -- Requires resolution of --> OQ
    S -- Contributes to --> S

    GP["Guiding Principle"] -- Supports --> S
    GP -- Informs --> REQ

    OQ -. Related to .-> S
    OQ -. Related to .-> REQ
```

Solid arrows are typed (causal) relationships; dashed arrows are untyped "related to" associations. Each relationship is built once, from whichever side's own source spec names it — e.g. `Strategy → Defines → Strategy` (a Strategy that defines one of type Future state) is one link, shown with the reverse label on the other side.

| Source | Relationship | Target | Reverse label |
| --- | --- | --- | --- |
| Strategy | Drives | Requirement | Is driven by |
| Strategy | Defines | Strategy | Is defined by |
| Strategy | Requires resolution of | Open Question | Resolution is required by |
| Strategy | Contributes to | Strategy | Is contributed to by |
| Pain Point | Drives | Strategy | Is driven by |
| Pain Point | Motivates | Requirement | Is motivated by |
| Pain Point | Raises | Open Question | Is raised by |
| Pain Point | Related to *(untyped)* | Strategy | — |
| Pain Point | Duplicate of | Pain Point | Is duplicated by |
| Guiding Principle | Supports | Strategy | Is supported by |
| Guiding Principle | Informs | Requirement | Is informed by |
| Open Question | Related to *(untyped)* | Strategy / Requirement | — |

`Strategy → Contributes to → Strategy` is the mechanism for a project Strategy to reference the organisation Strategy (or another Strategy) it implements a slice of — see [Overview → The chain](./overview.md#the-organisation-strategy--project-strategy--requirements--implementation-chain).

Adding a link needs the **Link** or **Manage** permission on the record, which a Project Manager and the role that manages that kind of record (such as Strategy Owner or Pain Point Manager) hold and an organisation can give to others with the [Link editor role](../../core-features/role-management.md#the-link-editor-role).

Strategy and Guiding Principle additionally support **Supersedes** / **Is superseded by** the same way Decision Management's own Decisions do: creating the link and having the new record itself reach Approved is what flips the old one's status to Superseded. Pain Point and Open Question have no supersession concept — a Pain Point declared obsolete by another is instead recorded with the untyped **Duplicate of** relationship above.

## Links to Decisions

With the [Decision Management module](../decision-management-module/overview.md) on, a [Decision links to these records](../decision-management-module/relationships-and-templates.md#decision-and-the-records-behind-it). Each reads from both sides:

| From a Decision | To | Read from the other side |
| --- | --- | --- |
| Addresses | Pain Point | Is addressed by |
| Resolves | Open Question | Is resolved by |
| Supports | Strategy | Is supported by |
| Guided by | Guiding Principle | Guides |

**Create a new record** in an Open Question's Links panel makes the Decision and the link in one step. Marking the Open Question Resolved stays a separate act.

## Pain Point type vocabulary

Pain Point is the only one of the four artefact types with a configurable type — see [Pain Point → Pain Point type vocabulary](./pain-point.md#pain-point-type-vocabulary) for the org-shared-base/project-override model and the Market/User/Operator defaults.

## Where this fits

See each artefact's own page — [Strategy](./strategy.md), [Pain Point](./pain-point.md), [Guiding Principle](./guiding-principle.md), [Open Question](./open-question.md) — for its own fields, lifecycle, roles, and relationships in full, and [Requirements management → Traceability links](../../core-features/requirements-management.md#traceability-links) for how a Requirement-side link to a Strategy, Pain Point, or Guiding Principle shows up from that side.
