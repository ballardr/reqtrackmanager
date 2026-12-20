---
sidebar_position: 14
---

# Overview

The Context & Strategy module gives an organisation or project a place to record *why* it's doing what it's doing, before that reasoning ends up scattered across slide decks and meeting notes. It captures five kinds of first-class, linkable content: **Strategy** (the objective and the plan to get there), **Future State** (the vision that objective is aiming at), **Pain Point** (the problems motivating it), **Guiding Principle** (the standing constraints and values decisions should be checked against), and **Open Question** (the things that still need deciding before the picture is complete).

For example, an organisation records a Strategy ("lead the market in autonomous aerial inspection"), a project records its own Strategy that implements a slice of it ("win the populated-corridor inspection contract"), that project Strategy is linked to a Future State elaborating the vision and to the Requirements that realise it, and a Pain Point uncovered during discovery is linked back to the Strategy it motivated. Anyone can later trace a Requirement back through the Strategy that drove it to the organisational objective behind that.

| A project's Pain Points |
| --- |
| Falcon-3's Pain Points, scored per persona and filterable by status |
| ![Pain Points list for the Falcon-3 project showing seven Pain Points with status and score columns, a Blocker badge, and an Intentional badge](../../../static/img/screenshots/pain-point-list.png) |

## The five artefact types

| Artefact | Scope | When to use it |
| --- | --- | --- |
| [**Strategy**](./strategy.md) | Organisation or project | A specific objective and the plan for it — current state, desired future state, rationale, expected outcomes, constraints, and how success will be measured. An organisation records its own Strategy; a project can record a narrower Strategy that implements a slice of it. |
| [**Future State**](./future-state.md) | Organisation or project | The vision a Strategy is aiming at, as its own record — current state, desired state, a target date, outcomes, success measures, constraints, and assumptions. Kept separate from Strategy rather than folded into its "desired future state" field, because a Future State can need far more elaboration than a Strategy's own short summary field allows, especially at organisation scope. |
| [**Pain Point**](./pain-point.md) | Project only | A problem, deficiency, or improvement opportunity motivating a Strategy or Requirement — with a source, its impact, supporting evidence, and a configurable type (Market/User/Operator by default). Any project member can raise one. |
| [**Guiding Principle**](./guiding-principle.md) | Organisation or project | A standing statement of value or constraint a later decision should be checked against (e.g. "prefer proven hardware over novel hardware for flight-critical systems") — kept versioned so the reasoning behind a decision that cited it stays resolvable even after the principle itself is superseded. |
| [**Open Question**](./open-question.md) | Project only | Something that still needs deciding before a Strategy, Future State, or Requirement can be considered settled — tracked through investigation to a resolution, rather than left open in a comment thread. |

## Enabling the module

Context & Strategy is **not** enabled by default — an org admin opts in per organisation from the organisation's Modules settings, the same entitlement/enablement mechanism every module uses (see [Modules → Overview](../overview.md#gating-entitlement--enablement--overrides)). Enabling it seeds that organisation's default Pain point types — **Market**, **User**, and **Operator** — available to every project in the organisation from that point on (see [Pain Point → Pain Point type vocabulary](./pain-point.md#pain-point-type-vocabulary)). Disabling the module hides its navigation and endpoints, but deletes no data.

This module is also the first (and, as of this writing, only) one to use [sub-component enablement](../overview.md#sub-component-enablement-finer-grained-than-a-whole-module): its five artefact types (Strategy, Future State, Pain Points, Guiding Principles, Open Questions) are each independently toggleable — an organisation sets each one's availability (Off, or on/off for new projects), and a project admin can switch it for their own project — on top of, not instead of, the whole-module enablement above. Set from Organisation admin → Modules and Project admin → Modules — see [Modules → Overview → Where to set this](../overview.md#where-to-set-this) for both, with screenshots.

## The Organisation Strategy → Project Strategy → Requirements → Implementation chain

```mermaid
flowchart LR
    OS["Organisation Strategy"] -->|narrowed by| PS["Project Strategy"]
    PS -->|drives| REQ["Requirements"]
    REQ -->|implemented as| IMPL["Implementation"]
    PP["Pain Point"] -->|drives| PS
    PS -->|defines| FS["Future State"]
```

A project Strategy doesn't have to reference an organisation Strategy, but when it does, this is the chain that lets someone start at a shipped Requirement and trace all the way back to the organisational objective it exists to serve — or start at the objective and see what's actually been built toward it.

| A project Strategy in Active status |
| --- |
| Falcon-3's Strategy record: its fields and version history, with its Defines, Is driven by and Drives links in the Links panel |
| ![Detail view of an Active Strategy for the Falcon-3 project, showing its fields and a Links panel with a Defines link to a Future State, an Is driven by link to a Pain Point and a Drives link to a Requirement](../../../static/img/screenshots/strategy-detail.png) |

## Navigation entries

The project navigation shows **three** entries for this module's five record types, because related lists share an entry and a tab strip:

| Navigation entry | Tabs | Notes |
| --- | --- | --- |
| **Strategy** | Strategies, Future states, Guiding principles | Opens Strategies. The tab strip is on each of the three lists. |
| **Pain points** | None | A list of its own. |
| **Decisions** | Decisions, Open questions | Shared with [Decision Management](../decision-management-module/overview.md): with both modules on, **Decisions** opens the decisions list and **Open questions** is its second tab. With Decision Management off, Open questions has its own navigation entry. |

```mermaid
flowchart LR
    S["Strategy entry"] --> T1["Strategies"]
    S --> T2["Future states"]
    S --> T3["Guiding principles"]
    D["Decisions entry"] --> T4["Decisions"]
    D --> T5["Open questions"]
    P["Pain points entry"]
```

A record keeps its own address, detail page and links; only the way to reach each list changes. A part of the module that is switched off for the project leaves its tab out, and when a group has one tab left the entry carries that list's own name and no tab strip is drawn. A project or organisation can rename a group under **Navigation names**, where the group has its own row. Organisation-scoped Strategy, Future State and Guiding Principle lists appear as panels on the organisation's **Dashboard** as well.

## Roles

Context & Strategy defines sixteen of its own roles, module-contributed rather than additions to the core role set. Strategy, Future State, and Guiding Principle each follow the same owner/approver shape at both organisation and project scope; Pain Point and Open Question, being project-scoped only, follow narrower shapes of their own:

| Artefact | Role | Scope | Grants |
| --- | --- | --- | --- |
| Strategy | **Strategy Owner** | Project | Creates and manages a project's Strategy records. |
| Strategy | **Strategy Approver** | Project | Approves, activates, supersedes, and withdraws a project's Strategy records. |
| Strategy | **Organisation Strategy Owner** | Organisation | The organisation-scoped equivalent of Strategy Owner. |
| Strategy | **Organisation Strategy Approver** | Organisation | The organisation-scoped equivalent of Strategy Approver. |
| Future State | **Future State Owner** | Project | Creates and manages a project's Future State records. |
| Future State | **Future State Approver** | Project | Approves, activates, supersedes, and withdraws a project's Future State records. |
| Future State | **Organisation Future State Owner** | Organisation | The organisation-scoped equivalent of Future State Owner. |
| Future State | **Organisation Future State Approver** | Organisation | The organisation-scoped equivalent of Future State Approver. |
| Pain Point | **Pain Point Manager** | Project | Triages, classifies, and decides Pain Points (reject/accept/address/close), and manages the project's own Pain Point type overrides. A single elevated role, not an owner/approver pair. |
| Pain Point | **Pain Point Type Admin** | Organisation | Manages the organisation's shared Pain Point type vocabulary. |
| Guiding Principle | **Guiding Principle Owner** | Project | Creates and manages a project's Guiding Principle records. |
| Guiding Principle | **Guiding Principle Approver** | Project | Approves, activates, supersedes, and withdraws a project's Guiding Principle records. |
| Guiding Principle | **Organisation Guiding Principle Owner** | Organisation | The organisation-scoped equivalent of Guiding Principle Owner. |
| Guiding Principle | **Organisation Guiding Principle Approver** | Organisation | The organisation-scoped equivalent of Guiding Principle Approver. |
| Open Question | **Open Question Owner** | Project | Assigns, prioritises, edits, and changes an Open Question's status, including withdrawing it. Does not itself resolve one. |
| Open Question | **Open Question Resolver** | Project | May mark an Open Question Completed — a deliberately separate role from Open Question Owner. |

Every role above composes with roles that already carry equivalent authority elsewhere — an org admin, or (for a project-scoped role) that project's own Project Manager can do everything the corresponding module role can. Every other project member can read this module's content once it's enabled, and — for Pain Point and Open Question specifically — create a new record without needing any of the roles above.

## Groups as owners

The **Owner** of a Pain Point, a Guiding Principle and an Open Question can be a user, an organisation group or a project group, so a team can stand behind a record instead of one nominee who may leave. The record shows the group's icon and name; hover to see its kind (Organisation group or Project group) and how many people it stands for. A group never gives anyone a right they do not already have; the roles above still decide who can edit.

- A project group can be named on a Pain Point, an Open Question or a project-level Guiding Principle in that project. An organisation-level Guiding Principle is shared by every project, so it can name users and organisation groups only.
- A Guiding Principle's version history lists who owned each version. If a group is later deleted, older versions show it as a deleted group.
- Deleting a group that still owns records asks the admin to hand them to a user or another group, or to leave them without an owner. Every owner here is optional, so leaving them empty is allowed.
- In the [Open Question register](./report-reference.md) a group owner is printed as `Name (Organisation group)` and counted as one owner in the By owner table; it is not an Unowned question.

## Data model at a glance

Full fields and a lifecycle diagram live on each artefact's own page (linked below); this table is a quick cross-artefact comparison of the two things that differ most between them:

| Artefact | Version history | Content locks from |
| --- | --- | --- |
| [Strategy](./strategy.md) | Full version history | Approved onward (Approved, Active, Withdrawn) |
| [Future State](./future-state.md) | Full version history | Approved onward (same as Strategy) |
| [Pain Point](./pain-point.md) | None — audit log only | Only the terminal states (Rejected, Withdrawn, Completed) — not Accepted/Addressed |
| [Guiding Principle](./guiding-principle.md) | Full version history | Approved onward (same as Strategy) |
| [Open Question](./open-question.md) | None — audit log only | Only the 2 terminal states (Completed, Cancelled) |

## In this section

- [Strategy](./strategy.md) — fields, lifecycle, roles, and relationships for a Strategy.
- [Future State](./future-state.md) — fields, lifecycle, roles, and relationships for a Future State.
- [Pain Point](./pain-point.md) — fields, lifecycle, roles, relationships, and the Pain Point type vocabulary.
- [Pain point scoring](./pain-point-scoring.md) — scoring Pain Points per persona on Severity, Frequency and Confidence, how the scores roll up, Blockers, and intentional limitations.
- [Guiding Principle](./guiding-principle.md) — fields, lifecycle, roles, and relationships for a Guiding Principle.
- [Open Question](./open-question.md) — fields, lifecycle, roles, and relationships for an Open Question.
- [Relationships and types](./relationships-and-types.md) — the bird's-eye view across all five artefact types at once, and the reserved Decision-target relationships not yet built.
- [Reports](./reports.md) — generating the nine reports (R1–R9), where to find them, their options, and exporting as PDF or CSV or over the API.
- [Report reference](./report-reference.md) — what each report shows and how to act on its gap lists.
- [AI assistant (MCP) integration](./mcp-integration.md) — the tools an AI assistant can call against this module's content.
- [Known limitations](./known-limitations.md) — what this module deliberately doesn't do yet.

## Where this fits

See [Modules → Overview](../overview.md) for how the module system itself works, and [Modules → Building your own module](../building-your-own-module.md) for how a module like this one is put together.
