---
sidebar_position: 57
---

# Requirement hierarchy

There is no separate hierarchy to configure. A hierarchy is what the [traceability rules](./traceability-rules.md) describe: one rule for each level, and as many levels as the organisation uses.

## Building a hierarchy

1. Define the [requirement types](../../core-features/requirements-management.md#requirement-types), for example Business, Stakeholder and Project Requirement.
2. Add one rule per level, each judging one type and requiring a link to the type above it.

```mermaid
flowchart BT
    P["Project Requirement"] -->|"rule: must derive from"| S["Stakeholder Requirement"]
    S -->|"rule: must derive from"| B["Business Requirement"]
    A["Action"] -.->|"rule: each Project Requirement<br/>must have an action linked to it"| P
```

A level can allow alternatives, for example a Project Requirement that derives from **either** a Stakeholder Requirement **or** a Compliance requirement. Other record types can take part: a rule may require a requirement to link to a Decision, a Stakeholder Need or any other type the project has.

## The tree of rules

The **Rules** tab of the project's **Traceability** page has a **Tree** view, derived from the rules in effect each time it is opened. Under each kind of record are the kinds required to link to it, with the rule, its level, the number of links it asks for, whether it is one of several alternatives and any limit to a parent or child project.

A kind that appears in several places is expanded once and marked **Shown above** afterwards. If no rule requires one kind of record to link to another, there is no hierarchy to show.

| The hierarchy the rules describe |
| --- |
| Each kind of record with the kinds required to link to it, and the rule that requires it |
| ![The rules of the Traceability page as a tree, showing requirement types as a tree, each branch naming the rule that requires the link](../../../static/img/screenshots/traceability-hierarchy.png) |

## Rank

A requirement type's **Rank** is its priority: 1 is the highest, types with the same rank are peers and a type may have none. The rank does not create a hierarchy and refuses nothing by itself. It is used in two ways:

- The tree marks **Rank conflict** where a rule makes a higher-ranked type derive from a lower-ranked one, which usually means the rule or the rank is the wrong way round.
- A rule's **Applies when** can test the rank, for example "applies to requirement types ranked 3 or lower".

## Where this fits

The links themselves are core and exist with or without rules: see [Links and traceability](../../core-features/links-and-traceability.md). To see which records reach which level, generate a [matrix](./matrices-and-coverage.md).
