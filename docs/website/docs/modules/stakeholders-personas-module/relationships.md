---
sidebar_position: 27
---

# Relationships

Beyond the Persona links and Needs described on their own pages, a Stakeholder or Persona can be related to the project's Pain Points, Requirements, Decisions and architecture elements. These links record traceability for the people side of the project — who feels a problem, who asked for something, who signed it off — independently of formal requirement-to-requirement traceability.

```mermaid
flowchart LR
    H["Stakeholder or Persona"] -->|Experiences| PP["Pain Point"]
    H -->|"Provides / Is affected by"| R["Requirement"]
    S["Stakeholder only"] -->|"Approves / Reviews"| R
    S -->|"Approves / Reviews"| D["Decision"]
    S -->|Consulted on| D
    H -->|Uses| E["Architecture element"]
```

## The relationship kinds

| Kind | From | To | Meaning |
| --- | --- | --- | --- |
| **Experiences** | Stakeholder or Persona | Pain Point | They feel this problem. Needs the [Context & Strategy](../context-strategy-module/overview.md) module. |
| **Provides** | Stakeholder or Persona | Requirement | They are the source of this Requirement. |
| **Is affected by** | Stakeholder or Persona | Requirement | This Requirement changes things for them. |
| **Consulted on** | Stakeholder | Decision | They were consulted when it was made. Needs the [Decision Management](../decision-management-module/overview.md) module. |
| **Approves** | Stakeholder | Requirement or Decision | They sign it off. |
| **Reviews** | Stakeholder | Requirement or Decision | They review it. |
| **Uses** | Stakeholder or Persona | Element | They use this part of the system. Needs the [System Architecture](../system-architecture-module/overview.md) module. |

A Persona can't be consulted, approve or review, because a Persona is an archetype rather than a person; the picker only offers a Persona the kinds that apply to it. These records describe a relationship only — approving here does not approve the Requirement or Decision itself, which still goes through its own approval workflow.

## Adding and removing

On a Stakeholder's or Persona's page, the **Links** panel beside the page lists each relationship with the wording of its kind ("Experiences", "Approves"), grouped by the type of record, with a link to each record's own page. Select **Add link**, choose the type of record, then the relationship (only kinds that fit a Stakeholder or Persona and that record type are offered), search for the record and add it. Removing one asks for confirmation and removes only the link — both records stay. Changing links needs the same role as editing that Stakeholder or Persona (Stakeholder Owner or Persona Owner), and the target must be in the same project (or a [parent or child project](../../core-features/links-and-traceability.md#linking-across-nested-projects)).

Links are always shown for the **current project**: an organisation-wide Stakeholder or Persona linked to Pain Points in two projects shows each project only its own. If a target's module is switched off, or you lack permission to view that type of record, its links are hidden rather than shown with a title you couldn't otherwise read.

An element that the organisation or another project owns can be the target while it is [shared](../system-architecture-module/overview.md) with this project; the link is hidden when the sharing ends.

## Reserved: Design

**Uses** can also point at a Design. It is not offered until a module provides Designs, and becomes available automatically when one is installed.

## Where this fits

See [Stakeholder Need](./stakeholder-need.md) for the "has need" and "gives rise to" links, [Stakeholder](./stakeholder.md#representing-personas) for "represents", and [AI assistant (MCP) integration](./mcp-integration.md) for the tools that read and change these links.
