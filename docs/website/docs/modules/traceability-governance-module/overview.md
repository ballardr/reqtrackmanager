---
sidebar_position: 50
---

# Overview

The Traceability & Governance module has two halves that share one set of settings:

- **Governance** sets policy for lifecycles, approvals, reviews and baselines, once for the organisation as **profiles**, and shows how a project stands against it in **Governance health**.
- **Traceability** states which links records are expected to have, shows where they are missing, handles approved exceptions, and produces matrices and coverage.

Each half works without the other. They meet in the [baseline policy](./baseline-policies.md), through which a missing link refuses a baseline or an approval.

For example, an organisation requires that every project passes a requirement through *Under review*, that Stakeholders may also decide change requests, that requirements are reviewed at least every 90 days, and that a stage baseline is refused when a requirement has no description. It writes this once as an Enforced profile; every project follows it, and one named project is exempt.

| Project admin: Baseline policy |
| --- |
| The checks in force for a project and where each comes from |
| ![Baseline policy page of the Falcon-3 Inspection Drone project listing the Required approvals and Required fields checks and the required Description and Owner fields, each naming the profile Regulated programmes or This project](../../../static/img/screenshots/governance-baseline-policy.png) |

## What Governance is, and is not

- **It sets and enforces policy.** A policy states who may approve, which states a record must pass through, how often it is reviewed and what must be true before a baseline.
- **It adds to the product's own rules.** Without Governance, every record type behaves as it always has; a policy can add approvers, require states, shorten a review interval or add a baseline check. The one restriction it can make is [Only these may approve](./lifecycle-and-approval-policies.md#approval-policy).
- **It is not a second workflow engine.** Each record type keeps its own states, locks and permissions. Governance supplies the policy that the one shared engine applies, so a record type behaves identically whichever module owns it.
- **It does not approve anything.** No policy, tool or setting approves a record on a person's behalf.

```mermaid
flowchart LR
    ORG["Organisation<br/>profiles"] --> POL["Effective policy<br/>of a project"]
    OWN["Project's own settings"] --> POL
    DEF["Built-in default<br/>of the record type"] --> POL
    POL --> ENG["Shared engine<br/>lifecycle · approval · review · baseline"]
    ENG --> REC["Requirements, Change requests,<br/>Decisions, Risks and the other governed types"]
    REC --> HLT["Governance health"]
```

## Governed record types

A record type is governed when it uses the shared engine. The built-in default of each type is its behaviour before Governance existed, so a project that configures nothing sees no change.

| Policy | Record types |
| --- | --- |
| Lifecycle | Requirement, Change request, Traceability exception, Decision, Strategy, Guiding Principle, Pain Point, Open Question, Risk, Enhancement request, Persona, Stakeholder, Stakeholder need, Element, Connection, Diagram, State machine diagram, Compliance requirement assessment, Project stage, Component stage |
| Approval | Requirement, Change request, Traceability exception, Decision, Strategy, Guiding Principle, Pain Point, Risk, Compliance requirement assessment |
| Review | Requirement, Risk, Compliance review, Stage status, Stage review, Traceability exception |
| Baseline | Every record type a baseline holds: Requirements and the records of each module that supports baselines |

A module that is not enabled for a project contributes no types to it. A module installed later adds its own types with no change to Governance.

## What Traceability is, and is not

- **It reads the links; it does not own them.** Linking records is a [core feature](../../core-features/links-and-traceability.md). Switching Traceability off removes no link and stops no link being made.
- **It reports first, and refuses only where a rule says so.** A Blocking rule can refuse a link past its maximum and a forward change of status; the baseline policy decides whether it also refuses a baseline or an approval. See [Status and enforcement](./status-and-enforcement.md).
- **It stores no copy of the links.** Statuses, matrices and coverage are generated when they are asked for.

```mermaid
flowchart LR
    LINKS["Links (core)"] --> RULES["Traceability rules"]
    RULES --> STATUS["Record status<br/>and coverage"]
    EXC["Approved exceptions"] --> STATUS
    LINKS --> MATRIX["Matrices, orphans,<br/>link columns"]
    STATUS --> BASE["Baseline policy<br/>(Governance)"]
    RULES -->|"Blocking rule"| REF["Refused link or<br/>change of status"]
```

## Parts of the module

The module has ten independently switchable parts, called [sub-components](../overview.md#sub-component-enablement-finer-grained-than-a-whole-module). When the module is enabled, all its parts are on; an administrator switches off those not wanted. A part switched off hides its screens and tools and keeps its data. In a project an [Enforced profile](./profiles.md#an-enforced-profile-keeps-the-module-on) applies to, the module and every part stay on.

| Half | Sub-component | What it provides | Needs |
| --- | --- | --- | --- |
| Governance | Lifecycle policies | Required states, a ban on skipping steps and a required stage workflow, in [profiles](./profiles.md) | |
| Governance | Approval policies | Roles and groups that may approve a record type, also or only | |
| Governance | Review policies | Review interval, reminder lead and default owner | |
| Governance | Baseline policies | Checks that run before a baseline | |
| Governance | Governance health | The Governance health tab of Project status, and its settings | |
| Governance | Required groups | [Groups every targeted project must hold](./required-groups.md), with their roles | |
| Traceability | Traceability rules | [Rules](./traceability-rules.md), the [requirement hierarchy](./requirement-hierarchy.md) and [record status](./status-and-enforcement.md) | |
| Traceability | Traceability exceptions | [Approved departures](./exceptions.md) from a rule | Traceability rules |
| Traceability | Traceability matrices | [Matrices, coverage, orphans and link columns](./matrices-and-coverage.md) | |
| Traceability | Cross-project traceability | Rules that count [links to parent and child projects](./cross-project-traceability.md) | Traceability rules |

Within Governance, the organisation also decides [which kinds of policy projects define for themselves](./project-policies.md). A project can also own [profiles](./profiles.md#profiles-a-project-owns) that set policy for itself and the projects nested in it.

## Enabling the module

Traceability & Governance is **not** enabled by default. A server administrator makes it available to an organisation, and an organisation administrator turns it on, in the same way as every module (see [Modules → Overview](../overview.md#gating-entitlement--enablement--overrides)). Disabling the module hides its screens and ends the enforcement of its policy, and deletes no data.

## Where the screens are

```mermaid
flowchart LR
    MOD["Traceability & Governance"] --> NAV["Project navigation"]
    MOD --> PADM["Project Administration<br/>Governance"]
    MOD --> OADM["Organisation Administration<br/>Governance"]
    NAV --> TP["Traceability<br/>Coverage, Matrices, Rules, Exceptions"]
    NAV --> GH["Project status<br/>Stages, Governance health"]
    PADM --> PSET["Governance overview, Profiles, Own profiles, Approval policy,<br/>Review policy, Link review policy, Baseline policy,<br/>Configuration requirements, Traceability rules, Health"]
    OADM --> OSET["Profiles, Project policies, Required groups,<br/>Cross-project traceability, Health"]
```

A tab or settings page appears only while its part is on.

## Roles and permissions

The module contributes four roles and five permissions, in addition to the core roles. The fifth permission, **Approve traceability exceptions**, is held by organisation administrators and project managers; no module role grants it.

| Role | Scope | Permission granted |
| --- | --- | --- |
| **Organisation Governance Manager** | Organisation | Manage organisation governance (profiles and organisation-level policy), and manage project governance in every project. Its holder is offered the Governance sections of organisation administration |
| **Governance Manager** | Project | Manage project governance (a project's approval, review and baseline policy, its profile choices and its health settings) |
| **Organisation Traceability Manager** | Organisation | Manage organisation traceability (profile rules and matrices, what status screens count across projects), and manage project traceability in every project |
| **Traceability Manager** | Project | Manages the project's traceability rules and matrices |

A holder of either governance permission can add approvers through an approval policy, including a role or group that includes them: see [Approval policy](./lifecycle-and-approval-policies.md#approval-policy).

Organisation administrators hold the organisation permissions, and project administrators and managers hold the two project management permissions within their project. Any project member can read a project's governance policy, health and traceability rules. Roles are described in [Roles, groups and access control](../../concepts/roles-groups-and-access-control.md) and [Role management](../../core-features/role-management.md).

## In this section

Governance:

- [Governance overview](./governance-overview.md): every governance setting of a project in one table, with its source, lock and the people who can change it.
- [Profiles](./profiles.md): Enforced, Default and Opt-in, targets and exemptions.
- [Lifecycle and approval policies](./lifecycle-and-approval-policies.md): required states, skipping, stage workflows and approver roles.
- [Review policies](./review-policies.md): interval, reminder lead and default owner.
- [Link review policies](./link-review-policies.md): what a link to a record that left force causes.
- [Baseline policies](./baseline-policies.md): the checks that run before a baseline.
- [Configuration requirements](./configuration-requirements.md): the modules, configuration checks and settings a project must have, at three levels, and what a profile applies or locks.
- [Governance health](./governance-health.md): progress per record type, reviews due and check results, in three modes.
- [Setup files](./setup-files.md): the whole configuration as one file, imported with a preview as a merge or a replace.

Traceability:

- [Traceability rules](./traceability-rules.md): which links are expected, templates and the full editor.
- [Requirement hierarchy](./requirement-hierarchy.md): requirement types, one rule per level and rank.
- [Status and enforcement](./status-and-enforcement.md): record status, the three levels and what refuses.
- [Traceability exceptions](./exceptions.md): approved departures, shown apart from met rules.
- [Matrices and coverage](./matrices-and-coverage.md): live views, orphans and link columns.
- [Cross-project traceability](./cross-project-traceability.md): parent and child projects, and what each person sees.

Both:

- [AI assistant (MCP) integration](./mcp-integration.md): the tools an AI assistant can call.
- [Known limitations](./known-limitations.md): what the module does not do yet.

## Where this fits

See [Modules → Overview](../overview.md) for the module system, [Lifecycles](../../core-features/lifecycles.md) for the project-level and organisation-level lifecycle settings that profiles extend, [Stages and baselining](../../core-features/stages-and-baselining.md) for the baseline that the checks protect, and [Requirements management](../../core-features/requirements-management.md#requirement-types) for the requirement types that rules use.
