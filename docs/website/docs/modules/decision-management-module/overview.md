---
sidebar_position: 9
---

# Overview

The Decision Management module gives "why did we choose this" an authoritative, linkable answer instead of leaving it in a meeting note or a chat thread. It records formal **Decisions** — architecture, design, engineering, strategy, and operational calls made during a project's lifecycle — as first-class, versioned, approvable records, each linkable back to the Requirements it affects and to other Decisions it depends on, supersedes, or conflicts with.

For example, a project team choosing between two authentication approaches records a Decision capturing the options considered, the chosen option, the rationale, and the consequences; that Decision can then be linked to the Requirements it implements, referenced by a later Decision that supersedes it once the approach changes, and pulled up by anyone later asking "why does this project use OAuth instead of SAML."

| The Decisions list |
| --- |
| A project's Decisions, filterable by status and type — a mix of Withdrawn, Approved, and Draft in this example (clear **Open only** to see the Approved and Withdrawn ones) |
| ![Decisions list for a project with Open only cleared, showing five Decisions in Withdrawn, Approved, Draft and Under review status, with type and owner columns](../../../static/img/screenshots/decision-list.png) |

The list opens on Decisions still to be made (Draft and Under review): **Open only** is ticked, and clearing it adds the Approved, Rejected, Withdrawn and Abandoned ones. A link that names a status opens the list with that status and **Open only** off.

## When to use a Decision Record

Use a Decision Record for a choice worth being able to answer for later — one with real consequences, alternatives that were seriously considered, or an owner accountable for it — not for routine implementation detail already covered by a requirement or a code comment. Recording the decision separately from the requirement it produced keeps the *why* (context, options considered, rationale, consequences) distinct from the *what* (the requirement's own content), and lets one decision justify several requirements, or several decisions each justify one part of a larger requirement.

## Enabling the module

Decision Management is **not** enabled by default — an org admin opts in per organisation from the organisation's Modules settings, the same entitlement/enablement mechanism every module uses (see [Modules → Overview](../overview.md#gating-entitlement--enablement--overrides)). Enabling it seeds each of that organisation's *root* projects with a default set of Decision types (see below); a project with a parent starts with none of its own and inherits its nearest ancestor's instead. Disabling the module hides its navigation and endpoints, but deletes no data. With [Context & Strategy](../context-strategy-module/overview.md#navigation-entries) also on, **Decisions** and **Open questions** share one navigation entry and one tab strip.

## The lifecycle

A Decision moves through a fixed sequence of statuses, enforced server-side — there is no way to skip a step or move backwards outside of the two terminal-ish exits:

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> UnderReview: submit for review
    Draft --> Abandoned: abandon (a reason)
    UnderReview --> Approved: approve
    UnderReview --> Rejected: reject
    UnderReview --> Abandoned: abandon (a reason)
    Approved --> Withdrawn: withdraw (a reason; Superseded when a new Decision that supersedes this one is itself Approved)
    Withdrawn --> Approved: reinstate
    Rejected --> Draft: restart
    Abandoned --> Draft: restart
```

A project can turn **Under review** off, so a Decision goes from Draft to Approved through the same approval, still needing the approver's permission and comment; an organisation can require them. See [Lifecycles](../../core-features/lifecycles.md).

**Rejected** and **Withdrawn** are both real, queryable statuses in their own right — a rejected or withdrawn (for example Superseded) Decision stays fully visible for historical purposes, filterable and reportable by its own status, rather than only recoverable from the audit log. A Decision's content fields (statement, options considered, chosen option, rationale, consequences, assumptions, constraints) become locked — no further edits — the moment it reaches **Approved** or **Superseded**; see [Data model and lifecycle](./data-model-and-lifecycle.md) for the full field list and supersession mechanics.

An ordinary project member can create a Decision and move it through **Draft → Under review** for a Decision they own (or one owned by a group they belong to), with no special grant needed. Approving, rejecting, withdrawing or superseding a Decision requires the **Decision Approver** role — see [Roles](#roles) below.

## Roles

Decision Management defines two of its own roles, module-contributed rather than new core role values:

| Role | Scope | Grants |
| --- | --- | --- |
| **Decision Owner** | Project | Creates and manages Decision records and how this project uses the organisation's Decision types (from that project's own Project Admin page) — the module's management-level role. |
| **Decision Approver** | Project | May approve, reject, and supersede Decisions in this project. |

Both compose with roles that already carry equivalent authority elsewhere: an org admin, or the project's own Project Manager can do everything either role can, on that project. Every other project member has read access once the module is enabled, plus the ability to create a Decision and propose/submit their own for review — no role grant is needed just to participate.

**Decision Approver works, by default, as a single flat, project-wide role** — it applies to every Decision Type in the project equally, and this remains true for a project that doesn't touch Role Management at all. An organisation can optionally narrow approval to specific Decision types (e.g. "only an Architecture Approver may approve an Architecture decision") by defining a role scoped to that Decision Type's approval permission — see [Role Management → Per-Decision-Type approval scoping](../../core-features/role-management.md#per-decision-type-approval-scoping).

## Decision types

A **Decision Type** (e.g. "Architecture", "Design", "Engineering", "Strategy", "Operational") categorises a Decision. The organisation owns the list: an organisation administrator adds, renames, reorders, deactivates and deletes types under **Organisation Admin → Decision Management → Decision types**, and every organisation is seeded with the five defaults above.

A project uses the organisation's types and can adapt them from its own **Project Admin → Decision types** page (a Decision Owner): rename or reorder a type for the project, switch it off, add a project-only type, or **hide** an organisation type that does not apply. Hiding affects only that project, Decisions that already use the type keep it, and **Add organisation defaults** shows a hidden type again. A [child project](../../concepts/organisations-and-projects.md) with no types of its own uses its nearest ancestor's list. A type that an approval policy names cannot be renamed, deleted or hidden until the policy is changed.

## Decision templates

A **Decision Template** is an org-scoped, opt-in preset of guidance text applied to a new Decision's free-text fields at creation time — a convenience for authoring, not a persistent relationship (a Decision keeps no reference back to the template it was created from). An organisation opts into any combination of three seeded ADR-style packs when the organisation itself is created:

| Template | What it provides |
| --- | --- |
| **Nygard (Classic ADR)** | Michael Nygard's original, minimal ADR format — Context, Decision, Consequences. |
| **MADR (Markdown Architectural Decision Records)** | The fuller ADR format — decision drivers, considered options, and pros/cons. |
| **Y-Statement** | The compressed, single-sentence ADR form. |

An organisation can also define its own custom templates alongside (or instead of) the seeded packs. Templates are kept under **Organisation resources → Decision templates**, because they are authored content the organisation shares with its projects.

| Managing an organisation's Decision templates |
| --- |
| The org-scoped Decision templates list, under Organisation resources |
| ![Decision templates list for an organisation showing Nygard, MADR, and Y-Statement templates with their descriptions](../../../static/img/screenshots/decision-templates.png) |

| Picking a template at creation time |
| --- |
| The "Start from a template" picker on the New decision form |
| ![New decision form with a "Start from a template" dropdown set to MADR](../../../static/img/screenshots/decision-create-template.png) |

## In this section

- [Data model and lifecycle](./data-model-and-lifecycle.md) — fields, supersession semantics, and content-lock-after-approval.
- [Relationships and templates](./relationships-and-templates.md) — Decision↔Requirement and Decision↔Decision links, and the relationship types still reserved for modules that don't exist yet.
- [Reports](./reports.md) — the decision register, approval ageing, decision log, and rationale coverage reports.
- [AI assistant (MCP) integration](./mcp-integration.md) — the read-only tools an AI assistant can call against a project's Decisions.
- [Known limitations](./known-limitations.md) — what this module deliberately doesn't do yet.

## Where this fits

See [Modules → Overview](../overview.md) for how the module system itself works, and [Modules → Building your own module](../building-your-own-module.md) for how a module like this one is put together.
